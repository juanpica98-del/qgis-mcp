"""Salidas gráficas del diseño: DXF (Civil 3D / AutoCAD), planos PDF y memoria de cálculo."""
import math
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages

AZUL, ROJO, VERDE, CAFE, GRIS = "#1f4e9c", "#c0392b", "#2e7d32", "#8d6e63", "#7f7f7f"
A3 = (16.54, 11.69)


def _cajetin(fig, C, titulo, hoja, n_hojas, escala=""):
    ax = fig.add_axes([0.0, 0.0, 1, 0.055])
    ax.axis("off")
    ax.add_patch(plt.Rectangle((0.01, 0.1), 0.98, 0.85, fill=False, lw=1))
    for x in (0.42, 0.62, 0.80, 0.90):
        ax.plot([x, x], [0.1, 0.95], "k", lw=0.6)
    ax.text(0.015, 0.55, C.nombre, fontsize=10, weight="bold", va="center")
    ax.text(0.015, 0.25, f"{C.clasificacion} · V = {C.v_diseno:.0f} km/h · AASHTO 2018", fontsize=7, va="center")
    ax.text(0.425, 0.52, titulo, fontsize=10, weight="bold", va="center")
    ax.text(0.625, 0.52, f"Escala: {escala}" if escala else "Sin escala", fontsize=8, va="center")
    ax.text(0.805, 0.52, "CRTM05 (EPSG:5367)", fontsize=8, va="center")
    ax.text(0.905, 0.52, f"Hoja {hoja} de {n_hojas}", fontsize=9, weight="bold", va="center")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)


def _contornos(ter, pts, paso=2.0, grid=10.0):
    xmin, ymin = pts[:, :2].min(axis=0); xmax, ymax = pts[:, :2].max(axis=0)
    gx, gy = np.meshgrid(np.arange(xmin, xmax, grid), np.arange(ymin, ymax, grid))
    gz = ter.z(gx, gy)
    return gx, gy, gz


def generar(C, eje, ras, pe, secs, vol, ter, pts, ss, zg, curvas, pvis, out, fuente, estacion):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment

    gx, gy, gz = _contornos(ter, pts)
    zmin, zmax = np.nanmin(gz), np.nanmax(gz)

    # ---------------------------------------------------------------- geometría en planta
    def linea_off(off_fn, paso=5.0):
        sts = np.r_[np.arange(0, eje.largo, paso), eje.largo]
        return np.array([eje.punto(s, off_fn(s))[0] for s in sts])

    eje_xy = linea_off(lambda s: 0.0, 2.0)
    by_st = {round(sc["st"], 3): sc for sc in secs}

    def vertices_lado(sc, nombre):
        lin = sc["diseno"]
        return [p for p in lin if (p[0] < 0) == (nombre == "izq") and abs(p[0]) > 1e-9]

    def poly3d(sc_list, fn):
        return [(*eje.punto(sc["st"], fn(sc)[0])[0], fn(sc)[1]) for sc in sc_list]

    lineas3d = {}
    for nombre, sg in (("izq", -1), ("der", 1)):
        for clave, off in (("BORDE_INT", C.borde_int), ("BORDE_CALZADA", C.borde_calzada), ("BORDE_ESPALDON", C.borde_espaldon)):
            lineas3d[f"{clave}_{nombre}"] = poly3d(secs, lambda sc, off=off, sg=sg: (sg * off, float(np.interp(sg * off, [p[0] for p in sc["diseno"]], [p[1] for p in sc["diseno"]]))))
        lineas3d[f"CHAFLAN_{nombre}"] = poly3d(secs, lambda sc, n=nombre: sc["lados"][n]["chaflan"])
    # fondo de cuneta: sólo tramos en corte
    cunetas = {"izq": [], "der": []}
    for nombre in ("izq", "der"):
        tramo = []
        for sc in secs:
            if sc["lados"][nombre]["tipo"].startswith("corte"):
                v = vertices_lado(sc, nombre)
                fondo = sorted(v, key=lambda p: abs(p[0]))[4] if len(v) > 4 else None   # bi, bc, be, fondo1, fondo2
                if fondo:
                    tramo.append((*eje.punto(sc["st"], fondo[0])[0], fondo[1]))
                    continue
            if len(tramo) > 1:
                cunetas[nombre].append(tramo)
            tramo = []
        if len(tramo) > 1:
            cunetas[nombre].append(tramo)

    # ---------------------------------------------------------------- DXF
    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.M
    capas = {"C-ROAD-CNTR": 1, "C-ROAD-EDGE": 7, "C-ROAD-SHLD": 8, "C-ROAD-MEDN": 2, "C-TOPO-MAJR": 33, "C-TOPO-MINR": 253,
             "C-GRAD-DAYL": 3, "C-STRM-DTCH": 5, "C-ROAD-TEXT": 7, "C-PROF-GRND": 33, "C-PROF-FGRD": 1, "C-PROF-GRID": 252,
             "C-SECT-GRND": 33, "C-SECT-FGRD": 1, "C-SECT-SUBG": 6, "C-SECT-GRID": 252, "C-ANNO-TTLB": 7}
    for n, c in capas.items():
        doc.layers.add(n, color=c)
    msp = doc.modelspace()
    # planta (3D real)
    msp.add_polyline3d([(x, y, float(ras.z(s)[0])) for (x, y), s in zip(eje_xy, np.r_[np.arange(0, eje.largo, 2.0), eje.largo])],
                       dxfattribs={"layer": "C-ROAD-CNTR"})
    for k, v in lineas3d.items():
        lay = ("C-GRAD-DAYL" if k.startswith("CHAFLAN") else "C-ROAD-SHLD" if "ESPALDON" in k
               else "C-ROAD-MEDN" if "INT" in k else "C-ROAD-EDGE")
        msp.add_polyline3d(v, dxfattribs={"layer": lay})
    for lado_ in cunetas.values():
        for tr in lado_:
            msp.add_polyline3d(tr, dxfattribs={"layer": "C-STRM-DTCH"})
    # curvas de nivel del terreno (cada 2 m, maestras cada 10 m)
    fig_tmp, ax_tmp = plt.subplots()
    cs = ax_tmp.contour(gx, gy, gz, levels=np.arange(math.floor(zmin / 2) * 2, zmax + 2, 2.0))
    for lev, segs in zip(cs.levels, cs.allsegs):
        lay = "C-TOPO-MAJR" if abs(lev % 10) < 1e-6 else "C-TOPO-MINR"
        for sgm in segs:
            if len(sgm) > 3:
                msp.add_lwpolyline(sgm[::2] if len(sgm) > 20 else sgm, dxfattribs={"layer": lay, "elevation": float(lev)})
    plt.close(fig_tmp)
    # estacionamiento
    for s in np.arange(0, eje.largo, 100.0):
        p, u = eje.punto(s)
        n = np.array([u[1], -u[0]])
        msp.add_line(tuple(p - n * 4), tuple(p + n * 4), dxfattribs={"layer": "C-ROAD-TEXT"})
        ang = math.degrees(math.atan2(u[1], u[0])) - 90
        t = msp.add_text(estacion(s), height=3.0 if s % 500 else 4.5, dxfattribs={"layer": "C-ROAD-TEXT", "rotation": ang})
        t.set_placement(tuple(p + n * 14), align=TextEntityAlignment.MIDDLE_CENTER)
    for cv in curvas:
        x, y = cv["pi_este"], cv["pi_norte"]
        msp.add_circle((x, y), 3, dxfattribs={"layer": "C-ROAD-TEXT"})
        msp.add_text(f"PI-{cv['curva']}  Δ={cv['delta_deg']:.2f}°  R={cv['radio']:.0f}  T={cv['tangente']:.2f}  L={cv['longitud']:.2f}",
                     height=3.5, dxfattribs={"layer": "C-ROAD-TEXT"}).set_placement((x + 6, y + 6))

    # perfil longitudinal (bloque al sur de la planta, esc. H 1:1, V ×10)
    x0p = float(pts[:, 0].min())
    y0p = float(pts[:, 1].min()) - 900
    zb = math.floor((np.nanmin(np.r_[zg, ras.pvi_z]) - 10) / 10) * 10
    zt = math.ceil((np.nanmax(np.r_[zg, ras.pvi_z]) + 10) / 10) * 10
    EX = 10.0
    P = lambda s, z: (x0p + s, y0p + (z - zb) * EX)
    for z in np.arange(zb, zt + 1, 10):
        msp.add_line(P(0, z), P(eje.largo, z), dxfattribs={"layer": "C-PROF-GRID"})
        msp.add_text(f"{z:.0f}", height=8, dxfattribs={"layer": "C-PROF-GRID"}).set_placement(P(-10, z), align=TextEntityAlignment.MIDDLE_RIGHT)
    for s in np.arange(0, eje.largo, 100):
        msp.add_line(P(s, zb), P(s, zt), dxfattribs={"layer": "C-PROF-GRID"})
        msp.add_text(estacion(s), height=6, dxfattribs={"layer": "C-PROF-GRID", "rotation": 90}).set_placement(P(s, zb - 2), align=TextEntityAlignment.MIDDLE_RIGHT)
    ok = np.isfinite(zg)
    msp.add_lwpolyline([P(s, z) for s, z in zip(ss[ok], zg[ok])], dxfattribs={"layer": "C-PROF-GRND"})
    sr = np.r_[np.arange(0, eje.largo, 2.0), eje.largo]
    msp.add_lwpolyline([P(s, z) for s, z in zip(sr, ras.z(sr))], dxfattribs={"layer": "C-PROF-FGRD"})
    for pv in pvis:
        msp.add_circle(P(pv["st"], pv["cota"]), 4, dxfattribs={"layer": "C-PROF-FGRD"})
        if pv["L"]:
            msp.add_text(f"PVI {pv['estacion']}  Z={pv['cota']:.2f}  L={pv['L']:.0f}  K={pv['K']}", height=6,
                         dxfattribs={"layer": "C-PROF-FGRD", "rotation": 90}).set_placement(P(pv["st"], pv["cota"] + 3))
    msp.add_text("PERFIL LONGITUDINAL  -  ESC. H 1:1  V 10:1 (exageración vertical ×10)", height=14,
                 dxfattribs={"layer": "C-ANNO-TTLB"}).set_placement(P(0, zt + 6))

    # secciones transversales (cada 100 m) en cuadrícula, escala 1:1
    sel = [sc for sc in secs if abs(sc["st"] / 100 - round(sc["st"] / 100)) < 1e-6]
    cols = 8
    xs0, ys0 = x0p, y0p - 300
    for i, sc in enumerate(sel):
        cx = xs0 + (i % cols) * 220
        cy = ys0 - (i // cols) * 120
        zr = sc["z_rasante"]
        Q = lambda o, z: (cx + o, cy + (z - zr))
        offs, zgs = sc["terreno"]
        lo, hi = sc["diseno"][0][0] - 15, sc["diseno"][-1][0] + 15
        m = (offs >= lo) & (offs <= hi) & np.isfinite(zgs)
        msp.add_lwpolyline([Q(o, z) for o, z in zip(offs[m], zgs[m])], dxfattribs={"layer": "C-SECT-GRND"})
        msp.add_lwpolyline([Q(o, z) for o, z in sc["diseno"]], dxfattribs={"layer": "C-SECT-FGRD"})
        oo, zd = sc["datum"]
        msp.add_lwpolyline([Q(o, z) for o, z in zip(oo[::4], zd[::4])], dxfattribs={"layer": "C-SECT-SUBG"})
        msp.add_line(Q(0, zr - 30), Q(0, zr + 30), dxfattribs={"layer": "C-SECT-GRID"})
        msp.add_text(f"{estacion(sc['st'])}  Rasante {zr:.2f}  C={sc['area_corte']:.1f} m²  R={sc['area_relleno']:.1f} m²",
                     height=3, dxfattribs={"layer": "C-ANNO-TTLB"}).set_placement(Q(0, zr - 34), align=TextEntityAlignment.MIDDLE_CENTER)
    doc.saveas(os.path.join(out, "carretera.dxf"))

    # ---------------------------------------------------------------- PDF
    hojas = []
    sec_pdf = [sc for sc in secs if abs(sc["st"] / 100 - round(sc["st"] / 100)) < 1e-6 or
               any(abs(sc["st"] - c[k]) < 1e-3 for c in eje.curvas for k in ("pc_st", "pt_st"))]
    POR_HOJA = 12
    n_sec_h = math.ceil(len(sec_pdf) / POR_HOJA)
    n_pf = math.ceil(eje.largo / 2000)
    total = 1 + 1 + n_pf + n_sec_h + 1
    path_pdf = os.path.join(out, "planos_carretera.pdf")
    hoja = 0
    with PdfPages(path_pdf) as pdf:
        # --- 1. Planta general
        hoja += 1
        fig = plt.figure(figsize=A3)
        mitad = eje.largo / 2
        for k_ax in range(2):
          s_a, s_b = k_ax * mitad, (k_ax + 1) * mitad
          ax = fig.add_axes([0.03, 0.535 - k_ax * 0.46, 0.72, 0.42])
          ax.contour(gx, gy, gz, levels=np.arange(math.floor(zmin / 2) * 2, zmax, 2), colors="#bcaaa4", linewidths=0.25)
          csM = ax.contour(gx, gy, gz, levels=np.arange(math.floor(zmin / 10) * 10, zmax, 10), colors=CAFE, linewidths=0.5)
          ax.clabel(csM, fmt="%d", fontsize=5)
          # relleno de plataforma y taludes
          L_ = np.array([(p[0], p[1]) for p in lineas3d["CHAFLAN_izq"]])
          R_ = np.array([(p[0], p[1]) for p in lineas3d["CHAFLAN_der"]])
          ax.fill(np.r_[L_[:, 0], R_[::-1, 0]], np.r_[L_[:, 1], R_[::-1, 1]], color="#f6e7c1", alpha=0.9, lw=0)
          for k, col, lw in (("BORDE_ESPALDON", GRIS, 0.5), ("BORDE_CALZADA", "k", 0.6), ("BORDE_INT", "#f9a825", 0.6)):
              for n in ("izq", "der"):
                  v = np.array(lineas3d[f"{k}_{n}"])
                  ax.plot(v[:, 0], v[:, 1], color=col, lw=lw)
          for n in ("izq", "der"):
              v = np.array(lineas3d[f"CHAFLAN_{n}"])
              ax.plot(v[:, 0], v[:, 1], color=VERDE, lw=0.6, ls="--")
              for tr in cunetas[n]:
                  tr = np.array(tr)
                  ax.plot(tr[:, 0], tr[:, 1], color=AZUL, lw=0.9)
          ax.plot(eje_xy[:, 0], eje_xy[:, 1], color=ROJO, lw=0.8, ls="-.")
          for s in np.arange(0, eje.largo, 500):
              p, u = eje.punto(s)
              n_ = np.array([u[1], -u[0]])
              ax.plot(*np.array([p - n_ * 45, p + n_ * 45]).T, "k", lw=0.6)
              ax.text(*(p + n_ * 80), estacion(s), fontsize=6.5, ha="center", va="center",
                      rotation=math.degrees(math.atan2(u[1], u[0])) - 90)
          for cv in curvas:
              ax.plot(cv["pi_este"], cv["pi_norte"], "^", color=ROJO, ms=5)
              ax.annotate(f"PI-{cv['curva']}\nR={cv['radio']:.0f} m\nΔ={cv['delta_deg']:.1f}°", (cv["pi_este"], cv["pi_norte"]),
                          xytext=(0, 14), textcoords="offset points", fontsize=6.5, ha="center")
          ax.set_aspect("equal", adjustable="box")
          ax.ticklabel_format(useOffset=False, style="plain")
          ax.tick_params(labelsize=6)
          ax.grid(True, lw=0.2, color="#ddd")
          pa = np.array([eje.punto(x)[0] for x in np.linspace(s_a, s_b, 50)])
          cx_, cy_ = (pa.max(0) + pa.min(0)) / 2
          bb = ax.get_window_extent(); asp = bb.height / bb.width
          half = max((pa[:, 0].max() - pa[:, 0].min()) / 2 + 120, ((pa[:, 1].max() - pa[:, 1].min()) / 2 + 120) / asp)
          ax.set_xlim(cx_ - half, cx_ + half); ax.set_ylim(cy_ - half * asp, cy_ + half * asp)
          ax.set_title(f"PLANTA {estacion(s_a)} - {estacion(s_b)}: eje, calzadas, espaldones, chaflanes 1:2 y cunetas", fontsize=10, weight="bold")
        # leyenda y cuadro de curvas
        axl = fig.add_axes([0.77, 0.08, 0.22, 0.88]); axl.axis("off"); axl.set_xlim(0, 1); axl.set_ylim(0, 1)
        y = 0.98
        for txt, col, ls_ in (("Eje de diseño", ROJO, "-."), ("Borde de calzada", "k", "-"), ("Borde interior / mediana", "#f9a825", "-"),
                              ("Borde de espaldón", GRIS, "-"), ("Chaflán (talud 1:2)", VERDE, "--"), ("Fondo de cuneta (corte)", AZUL, "-"),
                              ("Curva de nivel (2 m / 10 m)", CAFE, "-")):
            axl.plot([0, 0.12], [y, y], color=col, ls=ls_, lw=1.2)
            axl.text(0.15, y, txt, fontsize=8, va="center"); y -= 0.03
        axl.add_patch(plt.Rectangle((0, y - 0.01), 0.12, 0.02, color="#f6e7c1")); axl.text(0.15, y, "Huella de obra", fontsize=8, va="center")
        y -= 0.06
        axl.text(0, y, "CUADRO DE CURVAS HORIZONTALES", fontsize=8.5, weight="bold"); y -= 0.03
        for cv in curvas:
            for t in (f"PI-{cv['curva']}  ({cv['giro']})", f"  E {cv['pi_este']:.2f}  N {cv['pi_norte']:.2f}",
                      f"  Δ {cv['delta_deg']:.4f}°   R {cv['radio']:.0f} m", f"  T {cv['tangente']:.2f}   L {cv['longitud']:.2f}   E {cv['externa']:.2f}",
                      f"  PC {cv['pc']}   PT {cv['pt']}"):
                axl.text(0, y, t, fontsize=7, family="monospace"); y -= 0.022
            y -= 0.01
        y -= 0.02
        axl.text(0, y, "DATOS DEL EJE", fontsize=8.5, weight="bold"); y -= 0.03
        for t in (f"Longitud: {eje.largo:,.2f} m", f"Radio mínimo AASHTO: {C.r_min:.0f} m", f"Peralte máx.: {C.e_max * 100:.0f} %",
                  f"Terreno: {fuente[:46]}", f"  {len(pts):,} puntos de suelo"):
            axl.text(0, y, t, fontsize=7); y -= 0.022
        _cajetin(fig, C, "PLANTA GENERAL", hoja, total, "gráfica")
        pdf.savefig(fig); plt.close(fig)

        # --- 2. Sección típica
        hoja += 1
        fig = plt.figure(figsize=A3)
        for k, (titulo, tipo) in enumerate((("SECCIÓN TÍPICA EN CORTE (con cunetas)", "corte"), ("SECCIÓN TÍPICA EN RELLENO", "relleno"))):
            ax = fig.add_axes([0.04, 0.55 - k * 0.45, 0.92, 0.38])
            _seccion_tipica(ax, C, tipo)
            ax.set_title(titulo, fontsize=11, weight="bold", loc="left")
        _cajetin(fig, C, "SECCIONES TÍPICAS", hoja, total, "1:200 aprox.")
        pdf.savefig(fig); plt.close(fig)

        # --- 3. Perfil longitudinal
        for j in range(n_pf):
            hoja += 1
            s0, s1 = j * 2000, min((j + 1) * 2000, eje.largo)
            fig = plt.figure(figsize=A3)
            ax = fig.add_axes([0.06, 0.32, 0.92, 0.62])
            m = (ss >= s0) & (ss <= s1)
            srr = np.r_[np.arange(s0, s1, 2.0), s1]
            zrr = ras.z(srr)
            zgg = np.interp(srr, ss, zg)
            ax.fill_between(srr, zgg, zrr, where=zrr >= zgg, color="#f4c7a1", alpha=0.7, lw=0, label="Relleno")
            ax.fill_between(srr, zgg, zrr, where=zrr < zgg, color="#a5d6a7", alpha=0.7, lw=0, label="Corte")
            ax.plot(ss[m], zg[m], color=CAFE, lw=1, label="Terreno natural (eje)")
            ax.plot(srr, zrr, color=ROJO, lw=1.4, label="Rasante de diseño")
            for pv in pvis:
                if s0 - 1 <= pv["st"] <= s1 + 1:
                    ax.plot(pv["st"], pv["cota"], "o", mfc="w", mec=ROJO, ms=4)
                    if pv["L"]:
                        Lh = pv["L"] / 2
                        ax.plot([pv["st"] - Lh, pv["st"] + Lh], [ras.z(pv["st"] - Lh)[0], ras.z(pv["st"] + Lh)[0]], "|", color=AZUL, ms=10)
                        ax.annotate(f"PVI {pv['estacion']}\nZ = {pv['cota']:.2f}\n{pv['tipo']} L = {pv['L']:.0f} m\nK = {pv['K']} (mín {pv['K_min']:.0f})",
                                    (pv["st"], pv["cota"]), xytext=(0, 34), textcoords="offset points", fontsize=6, ha="center",
                                    arrowprops=dict(arrowstyle="-", lw=0.4))
            # pendientes
            for i in range(len(ras.pvi_st) - 1):
                sm = (ras.pvi_st[i] + ras.pvi_st[i + 1]) / 2
                if s0 <= sm <= s1:
                    g = (ras.pvi_z[i + 1] - ras.pvi_z[i]) / (ras.pvi_st[i + 1] - ras.pvi_st[i]) * 100
                    ax.text(sm, ras.z(sm)[0] - 4, f"{g:+.2f} %", fontsize=7, ha="center", color=ROJO,
                            rotation=math.degrees(math.atan(g / 100 * EX_PLOT(ax))), rotation_mode="anchor")
            for cv in eje.curvas:
                for sx, lbl in ((cv["pc_st"], "PC"), (cv["pt_st"], "PT")):
                    if s0 <= sx <= s1:
                        ax.axvline(sx, color=GRIS, lw=0.5, ls=":")
                        ax.text(sx, ax.get_ylim()[1], lbl, fontsize=6, ha="center", va="bottom")
            ax.set_xlim(s0, s1)
            ax.grid(True, lw=0.25, color="#ccc")
            ax.set_ylabel("Cota (m)")
            ax.set_xticks(np.arange(s0, s1 + 1, 100))
            ax.set_xticklabels([estacion(x) if x % 500 == 0 else "" for x in np.arange(s0, s1 + 1, 100)], fontsize=7)
            ax.legend(fontsize=7, loc="upper left", ncol=4)
            ax.set_title(f"PERFIL LONGITUDINAL  {estacion(s0)} - {estacion(s1)}  (exageración vertical ×10)", fontsize=11, weight="bold")
            # guitarra
            axg = fig.add_axes([0.06, 0.07, 0.92, 0.22], sharex=ax)
            axg.set_ylim(0, 4); axg.set_yticks([0.5, 1.5, 2.5, 3.5])
            axg.set_yticklabels(["Peralte izq/der (%)", "Corte(-)/Relleno(+) eje", "Cota rasante", "Cota terreno"], fontsize=7)
            for x in np.arange(s0, s1 + 1, 100):
                vv = next((v for v in vol if abs(v["st"] - x) < 1e-3), None)
                if not vv:
                    continue
                axg.text(x, 3.5, f"{vv['z_terreno']:.2f}", rotation=90, fontsize=5.5, ha="center", va="center")
                axg.text(x, 2.5, f"{vv['z_rasante']:.2f}", rotation=90, fontsize=5.5, ha="center", va="center", color=ROJO)
                axg.text(x, 1.5, f"{vv['corte_relleno_eje']:+.2f}", rotation=90, fontsize=5.5, ha="center", va="center")
                axg.text(x, 0.5, f"{vv['pend_calzada_izq_pct']:.1f}/{vv['pend_calzada_der_pct']:.1f}", rotation=90, fontsize=5, ha="center", va="center")
            for yy in (1, 2, 3):
                axg.axhline(yy, color="k", lw=0.4)
            axg.tick_params(axis="x", labelsize=6)
            _cajetin(fig, C, "PERFIL LONGITUDINAL", hoja, total, "H 1:10 000 · V 1:1 000 aprox.")
            pdf.savefig(fig); plt.close(fig)

        # --- 4. Secciones transversales
        for j in range(n_sec_h):
            hoja += 1
            fig = plt.figure(figsize=A3)
            grupo = sec_pdf[j * POR_HOJA:(j + 1) * POR_HOJA]
            for i, sc in enumerate(grupo):
                ax = fig.add_axes([0.04 + (i % 3) * 0.32, 0.72 - (i // 3) * 0.215, 0.29, 0.17])
                _dibujar_seccion(ax, sc, estacion)
            _cajetin(fig, C, "SECCIONES TRANSVERSALES", hoja, total, "H = V (sin exageración)")
            pdf.savefig(fig); plt.close(fig)

        # --- 5. Volúmenes y diagrama de masas
        hoja += 1
        fig = plt.figure(figsize=A3)
        st = np.array([v["st"] for v in vol])
        ax = fig.add_axes([0.06, 0.55, 0.9, 0.38])
        ax.bar(st, [v["area_corte"] for v in vol], width=16, color="#66bb6a", label="Área de corte (m²)")
        ax.bar(st, [-v["area_relleno"] for v in vol], width=16, color="#ef8a62", label="Área de relleno (m², negativa)")
        ax.axhline(0, color="k", lw=0.5); ax.grid(True, lw=0.25); ax.legend(fontsize=8)
        ax.set_title("ÁREAS DE CORTE Y RELLENO POR ESTACIÓN (a subrasante)", fontsize=11, weight="bold")
        ax2 = fig.add_axes([0.06, 0.1, 0.9, 0.38], sharex=ax)
        ax2.plot(st, [v["ordenada_masas"] / 1000 for v in vol], color=AZUL, lw=1.4)
        ax2.fill_between(st, 0, [v["ordenada_masas"] / 1000 for v in vol], color=AZUL, alpha=0.12)
        ax2.axhline(0, color="k", lw=0.6); ax2.grid(True, lw=0.25)
        ax2.set_ylabel("Ordenada (miles de m³)")
        ax2.set_title(f"DIAGRAMA DE MASAS (Brückner) - corte - relleno × {C.factor_relleno:.2f}", fontsize=11, weight="bold")
        ax2.set_xticks(np.arange(0, eje.largo, 500)); ax2.set_xticklabels([estacion(x) for x in np.arange(0, eje.largo, 500)], fontsize=7)
        tc, tr = vol[-1]["acum_corte"], vol[-1]["acum_relleno"]
        ax2.text(0.01, 0.97, f"Corte total {tc:,.0f} m³ · Relleno total {tr:,.0f} m³ · Relleno ×{C.factor_relleno} = {tr * C.factor_relleno:,.0f} m³ · "
                 f"{'Sobrante (bote)' if tc > tr * C.factor_relleno else 'Faltante (préstamo)'} {abs(tc - tr * C.factor_relleno):,.0f} m³",
                 transform=ax2.transAxes, fontsize=9, va="top", bbox=dict(fc="w", ec="k", lw=0.5))
        _cajetin(fig, C, "MOVIMIENTO DE TIERRAS", hoja, total)
        pdf.savefig(fig); plt.close(fig)

    # vista previa PNG de la planta + una sección
    resumen = dict(largo=eje.largo, n_curvas=len(curvas), corte=vol[-1]["acum_corte"], relleno=vol[-1]["acum_relleno"],
                   hojas_pdf=total, n_secciones=len(secs), n_secciones_dxf=len(sel))
    return resumen


def EX_PLOT(ax):
    """Relación de aspecto (y/x en unidades de pantalla) para rotar etiquetas de pendiente."""
    fig = ax.figure
    bb = ax.get_window_extent()
    x0, x1 = ax.get_xlim(); y0, y1 = ax.get_ylim()
    return (bb.height / (y1 - y0)) / (bb.width / (x1 - x0)) if (x1 - x0) and (y1 - y0) else 1


def _dibujar_seccion(ax, sc, estacion):
    offs, zg = sc["terreno"]
    lin = np.array(sc["diseno"])
    lo, hi = lin[0, 0] - 10, lin[-1, 0] + 10
    m = (offs >= lo) & (offs <= hi)
    oo, zd = sc["datum"]
    zt_d = np.interp(oo, offs, zg)
    ax.fill_between(oo, zd, zt_d, where=zd > zt_d, color="#f4c7a1", lw=0)
    ax.fill_between(oo, zd, zt_d, where=zd <= zt_d, color="#a5d6a7", lw=0)
    ax.plot(offs[m], zg[m], color=CAFE, lw=0.8)
    ax.plot(lin[:, 0], lin[:, 1], color=ROJO, lw=1.0)
    ax.plot(oo, zd, color="#6a1b9a", lw=0.5, ls="--")
    zr = sc["z_rasante"]
    ax.axvline(0, color=GRIS, lw=0.4, ls="-.")
    ax.set_aspect("equal", adjustable="datalim")
    ax.set_xlim(lo, hi)
    ax.tick_params(labelsize=5)
    ax.grid(True, lw=0.2, color="#ddd")
    ti = sc["lados"]["izq"]["tipo"].split()[0]
    td = sc["lados"]["der"]["tipo"].split()[0]
    ax.set_title(f"{estacion(sc['st'])}   rasante {zr:.2f}   TN {sc['z_terreno_eje']:.2f}", fontsize=7, weight="bold", pad=2)
    ax.text(0.01, 0.97, f"C {sc['area_corte']:.1f} m²\nR {sc['area_relleno']:.1f} m²", transform=ax.transAxes, fontsize=5.5, va="top")
    ax.text(0.99, 0.97, f"izq: {ti} · der: {td}\nbombeo {sc['pend_izq'] * 100:.1f} / {sc['pend_der'] * 100:.1f} %",
            transform=ax.transAxes, fontsize=5.5, va="top", ha="right")


def _seccion_tipica(ax, C, tipo):
    bi, bc, be = C.borde_int, C.borde_calzada, C.borde_espaldon
    z = lambda o: (-C.bombeo * (min(abs(o), bc) - bi) if abs(o) >= bi else 0) - (C.pend_espaldon * (abs(o) - bc) if abs(o) > bc else 0)
    zbe = z(be)
    pts = []
    for sg in (-1, 1):
        lado = [(sg * bi, 0), (sg * bc, z(bc)), (sg * be, zbe)]
        if tipo == "corte":
            o1 = be + C.cuneta_prof * C.cuneta_talud_int
            o2 = o1 + C.cuneta_fondo
            hc = 4.0
            lado += [(sg * o1, zbe - C.cuneta_prof), (sg * o2, zbe - C.cuneta_prof), (sg * (o2 + hc * C.talud_corte), zbe - C.cuneta_prof + hc)]
        else:
            hr = 3.5
            lado += [(sg * (be + hr * C.talud_relleno), zbe - hr)]
        pts.append(lado)
    izq, der = pts
    lin = izq[::-1] + [(0, 0)] + der
    P = np.array(lin)
    # terreno esquemático
    tx = np.array([P[0, 0] - 6, P[0, 0], P[-1, 0], P[-1, 0] + 6])
    if tipo == "corte":
        tz = np.array([P[0, 1] + 0.6, P[0, 1], P[-1, 1], P[-1, 1] + 0.6])
        ax.fill_between(P[:, 0], np.interp(P[:, 0], tx, tz), P[:, 1], color="#a5d6a7", alpha=0.6)
    else:
        tz = np.array([P[0, 1] + 0.3, P[0, 1], P[-1, 1], P[-1, 1] - 0.3])
        ax.fill_between(P[:, 0], P[:, 1] - C.espesor_pavimento * (np.abs(P[:, 0]) <= be), np.interp(P[:, 0], tx, tz),
                        color="#f4c7a1", alpha=0.6)
    ax.plot(tx, tz, color=CAFE, lw=1, ls="--")
    # pavimento
    pav_top = [p for p in lin if abs(p[0]) <= be + 1e-9]
    pt_ = np.array(pav_top)
    ax.fill_between(pt_[:, 0], pt_[:, 1], pt_[:, 1] - C.espesor_pavimento, color="#555", alpha=0.85)
    ax.plot(P[:, 0], P[:, 1], color=ROJO, lw=1.6)
    # barrera New Jersey
    ax.fill([-0.3, -0.12, -0.08, 0.08, 0.12, 0.3], [0, 0.33, 0.81, 0.81, 0.33, 0], color="#bbb", ec="k", lw=0.6)
    # cotas
    def cota(x0, x1, y, txt):
        ax.annotate("", (x0, y), (x1, y), arrowprops=dict(arrowstyle="<->", lw=0.6))
        ax.text((x0 + x1) / 2, y + 0.15, txt, ha="center", fontsize=7)
    y = 2.6
    for sg in (-1, 1):
        cota(sg * 0.3, sg * bi, y, f"{C.espaldon_int:.2f}")
        for k in range(C.n_carriles_sentido):
            a = bi + k * C.carril
            cota(sg * a, sg * (a + C.carril), y, f"{C.carril:.2f}")
        cota(sg * bc, sg * be, y, f"{C.espaldon_ext:.2f}")
    cota(-0.3, 0.3, y + 0.8, f"{C.barrera:.2f}")
    cota(-be, be, y + 1.6, f"Corona {2 * be:.2f} m")
    for sg in (-1, 1):
        ax.text(sg * (bi + bc) / 2, z((bi + bc) / 2) + 0.25, f"{C.bombeo * 100:.0f} %", ha="center", fontsize=7)
        ax.text(sg * (bc + be) / 2, zbe + 0.3, f"{C.pend_espaldon * 100:.0f} %", ha="center", fontsize=7)
        ax.text(sg * (bi + C.carril / 2), -1.2, "Carril", ha="center", fontsize=6)
        if tipo == "corte":
            o1 = be + C.cuneta_prof * C.cuneta_talud_int
            ax.text(sg * (o1 + C.cuneta_fondo / 2), zbe - C.cuneta_prof - 0.55,
                    f"Cuneta trapecial\nh={C.cuneta_prof:.2f} b={C.cuneta_fondo:.2f}\ntaludes 1:{C.cuneta_talud_int:.0f}",
                    ha="center", va="top", fontsize=6.5, color=AZUL)
            ax.text(sg * (o1 + C.cuneta_fondo + 4), zbe + 1.3, f"Contratalud\n1V:{C.talud_corte:.0f}H", ha="center", fontsize=7.5, color=VERDE)
        else:
            ax.text(sg * (be + 4.0), zbe - 1.2, f"Talud de relleno\n1V:{C.talud_relleno:.0f}H", ha="center", fontsize=7.5, color=VERDE)
    ax.text(0, -1.9, f"Estructura de pavimento e = {C.espesor_pavimento:.2f} m (carpeta 0.10 + base 0.20 + subbase 0.30)",
            ha="center", fontsize=7)
    ax.text(0, 1.2, "Barrera\nNew Jersey", ha="center", fontsize=6)
    ax.set_aspect("equal")
    ax.set_xlim(P[0, 0] - 3, P[-1, 0] + 3)
    ax.set_ylim(-6 if tipo == "relleno" else -3, 5.2)
    ax.axis("off")


def memoria(C, eje, ras, pe, secs, vol, curvas, pvis, out, fuente, estacion, resumen, n_pts):
    g = ras.grades() * 100
    tc, tr = vol[-1]["acum_corte"], vol[-1]["acum_relleno"]
    h_rell = [max(v["h_talud_izq"] if "relleno" in v["talud_izq"] else 0, v["h_talud_der"] if "relleno" in v["talud_der"] else 0) for v in vol]
    h_corte = [max(v["h_talud_izq"] if "corte" in v["talud_izq"] else 0, v["h_talud_der"] if "corte" in v["talud_der"] else 0) for v in vol]
    ok = lambda b: "Cumple" if b else "NO cumple"
    k_ok = all((p["K"] or 99) >= (p["K_min"] or 0) - 0.05 or (p["L"] or 0) >= C.l_cv_min for p in pvis if p["tipo"])
    L = []
    w = L.append
    w(f"# Memoria de cálculo - {C.nombre}\n")
    w(f"**Clasificación:** {C.clasificacion}  ")
    w(f"**Norma:** AASHTO, *A Policy on Geometric Design of Highways and Streets* (Green Book, 7.ª ed. 2018), sistema métrico  ")
    w(f"**Sistema de coordenadas:** CR05 / CRTM05 (EPSG:5367), cotas ortométricas  ")
    w(f"**Terreno:** {fuente}; {n_pts:,} puntos de suelo, modelo TIN (Delaunay)\n")
    if "DEMOSTRACIÓN" in fuente:
        w("> **Importante:** el terreno de este ejemplo es una nube de puntos *de demostración* derivada del modelo SRTM 1\" "
          "(resolución ~30 m, incluye dosel). Para un proyecto real sustituya la nube por el levantamiento LiDAR/fotogramétrico "
          "clasificado (`python disenar_carretera.py --nube su_nube.las --pis \"...\"`) y valide con topografía de campo.\n")
    w("## 1. Criterios de diseño (AASHTO 2018)\n")
    w("| Parámetro | Valor | Referencia |\n|---|---|---|")
    for a, b, c in (("Velocidad de diseño", f"{C.v_diseno:.0f} km/h", "Cap. 2 / 7 - arterial rural, terreno ondulado"),
                    ("Peralte máximo e_max", f"{C.e_max * 100:.0f} %", "Cap. 3, sección 3.3.3"),
                    ("Fricción lateral f_max", f"{C.f_max:.2f}", "Cap. 3, tabla 3-7"),
                    ("Radio mínimo R = V²/127(e+f)", f"{C.r_min:.1f} m → adoptado {C.radio:.0f} m", "Cap. 3, ec. 3-8"),
                    ("Distancia de visibilidad de parada", f"{C.dvp:.0f} m", "Cap. 3, tabla 3-1"),
                    ("K mínimo cresta / columpio", f"{C.k_cresta:.0f} / {C.k_columpio:.0f}", "Cap. 3, tablas 3-34 y 3-36"),
                    ("Longitud mínima de curva vertical 0.6 V", f"{C.l_cv_min:.0f} m", "Cap. 3, sección 3.4.6"),
                    ("Pendiente máxima", f"{C.pend_max * 100:.0f} %", "Cap. 7, tabla 7-2 (arterial rural, ondulado, 80 km/h)"),
                    ("Gradiente relativo máx. de borde Δ", f"{C.delta_rel * 100:.2f} %", "Cap. 3, tabla 3-15"),
                    ("Ancho de carril", f"{C.carril:.2f} m × {2 * C.n_carriles_sentido} carriles", "Cap. 4 / 7"),
                    ("Espaldón exterior / interior", f"{C.espaldon_ext:.2f} m / {C.espaldon_int:.2f} m", "Cap. 4 / 8 (arterial dividida)"),
                    ("Mediana", f"{C.barrera + 2 * C.espaldon_int:.2f} m con barrera de concreto", "Cap. 4.11 / 8"),
                    ("Bombeo calzada / espaldón", f"{C.bombeo * 100:.0f} % / {C.pend_espaldon * 100:.0f} %", "Cap. 4.2"),
                    ("Taludes de corte y relleno", f"1V:{C.talud_corte:.0f}H", "Requerimiento del proyecto; Cap. 4.6 y Roadside Design Guide"),
                    ("Cuneta", f"trapecial, h = {C.cuneta_prof:.2f} m, b = {C.cuneta_fondo:.2f} m, talud interior 1V:{C.cuneta_talud_int:.0f}H", "Cap. 4.8")):
        w(f"| {a} | {b} | {c} |")
    w(f"\nAncho de corona: {2 * C.borde_espaldon:.2f} m (2 × [{C.espaldon_int:.2f} + {C.n_carriles_sentido}×{C.carril:.2f} + {C.espaldon_ext:.2f}] + barrera {C.barrera:.2f}).\n")
    w("## 2. Alineamiento horizontal\n")
    w(f"Longitud del eje: **{eje.largo:,.2f} m** ({estacion(0)} a {estacion(eje.largo)}), {len(curvas)} curvas circulares simples.\n")
    w("| Curva | Giro | Δ (°) | R (m) | T (m) | L (m) | E (m) | PC | PT | R ≥ Rmín |\n|---|---|---|---|---|---|---|---|---|---|")
    for c in curvas:
        w(f"| PI-{c['curva']} | {c['giro']} | {c['delta_deg']:.4f} | {c['radio']:.0f} | {c['tangente']:.2f} | {c['longitud']:.2f} | {c['externa']:.2f} | {c['pc']} | {c['pt']} | {ok(c['radio'] >= C.r_min)} |")
    w("\n### Peralte (AASHTO, método 5; 2/3 de la transición en tangente)\n")
    w(f"e = e_max·[2(Rmín/R) − (Rmín/R)²]; Lr = w·n·e/Δ·b_w con w = {C.carril} m, n = {C.n_carriles_sentido}, b_w = 0.75; "
      "Lt = (e_NC/e)·Lr. Cada calzada gira alrededor de su borde interior (junto a la mediana).\n")
    w("| Curva | e (%) | Lr (m) | Lt (m) | Bombeo normal | Peralte total | Peralte total | Bombeo normal |\n|---|---|---|---|---|---|---|---|")
    for t in pe:
        w(f"| PI-{t['curva']} | {t['e'] * 100:.1f} | {t['Lr']:.0f} | {t['Lt']:.2f} | {estacion(t['bombeo_normal_entrada'])} | {estacion(t['peralte_total_desde'])} | {estacion(t['peralte_total_hasta'])} | {estacion(t['bombeo_normal_salida'])} |")
    w("\n## 3. Alineamiento vertical (perfil longitudinal)\n")
    w("Rasante optimizada (SLSQP con restricciones): minimiza el movimiento de tierras estimado con la sección típica y el desbalance "
      "corte / relleno×factor, con pendientes ≤ "
      f"{C.pend_max * 100:.0f} %, curvas verticales parabólicas con K ≥ K mínimo y L ≥ {C.l_cv_min:.0f} m.\n")
    w("| PVI | Estación | Cota | g entrada (%) | g salida (%) | A (%) | Tipo | L (m) | K | K mín | Verif. |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for p in pvis:
        f = lambda v, d=3: "" if v is None else f"{v:.{d}f}"
        ver = "" if not p["tipo"] else ok((p["K"] or 0) >= p["K_min"] - 0.05 or p["L"] >= C.l_cv_min and abs(p["A_pct"]) * p["K_min"] <= p["L"] + 0.5)
        w(f"| {p['pvi']} | {p['estacion']} | {p['cota']:.2f} | {f(p['pend_entrada_pct'], 2)} | {f(p['pend_salida_pct'], 2)} | {f(p['A_pct'], 2)} | {p['tipo'] or ''} | {f(p['L'], 0)} | {f(p['K'], 1)} | {f(p['K_min'], 0)} | {ver} |")
    w(f"\nPendiente máxima: **{np.max(np.abs(g)):.2f} %** ({ok(np.max(np.abs(g)) <= C.pend_max * 100 + 1e-6)}); mínima: {np.min(np.abs(g)):.2f} %. "
      f"Curvas verticales: {ok(k_ok)} con K mínimo.\n")
    largos = [(ras.pvi_st[i], ras.pvi_st[i + 1], g[i]) for i in range(len(g)) if g[i] > 3.0 and ras.pvi_st[i + 1] - ras.pvi_st[i] > 300]
    if largos:
        w("**Longitud crítica de pendiente (AASHTO Cap. 3.4.2):** para un camión de 120 kg/kW y reducción de 15 km/h, la longitud "
          "crítica en pendientes de 4-5 % es de unos 230-300 m. Tramos en ascenso que la superan: " +
          ", ".join(f"{estacion(a)}–{estacion(b)} ({gg:+.2f} %)" for a, b, gg in largos) +
          ". Evaluar **carril de ascenso** (Cap. 3.4.3) según el volumen de camiones.\n")
    planos = [i for i in range(len(g)) if abs(g[i]) < C.pend_min_cuneta * 100]
    if planos:
        w(f"Tramos con pendiente < {C.pend_min_cuneta * 100:.1f} %: " + ", ".join(f"{estacion(ras.pvi_st[i])}–{estacion(ras.pvi_st[i + 1])}" for i in planos) +
          ". En corte, dar a la cuneta pendiente propia (perfil de cuneta independiente) o revestirla.\n")
    w("## 4. Secciones transversales, taludes y cunetas\n")
    w(f"Secciones cada {C.intervalo_secciones:.0f} m y en PC/PT ({len(secs)} secciones). En **corte** la sección lleva cuneta trapecial a cada lado "
      f"(talud interior 1:{C.cuneta_talud_int:.0f}, fondo {C.cuneta_fondo:.2f} m, {C.cuneta_prof:.2f} m bajo el borde del espaldón) y contratalud 1V:{C.talud_corte:.0f}H "
      f"hasta el chaflán; en **relleno**, talud 1V:{C.talud_relleno:.0f}H desde el borde del espaldón hasta el terreno.\n")
    w(f"- Altura máxima de talud de corte: **{max(h_corte):.1f} m**; de relleno: **{max(h_rell):.1f} m**.")
    n_gr = sum(1 for h in h_rell if h > 3.0)
    w(f"- Secciones con relleno > 3 m: {n_gr}. AASHTO/Roadside Design Guide: un talud 1:2 **no es recuperable**; "
      "colocar **defensa metálica (guardavía)** en esos tramos, o tender el talud a 1:4 donde haya espacio.")
    altos = [v["estacion"] for v, h in zip(vol, h_corte) if h > 10]
    if altos:
        w(f"- Cortes con más de 10 m de altura ({len(altos)} secciones): requieren estudio geotécnico; prever bermas de 3 m cada 7-10 m de altura.")
    w("- Cunetas: verificar capacidad hidráulica (Manning) con el caudal de diseño; descargar a alcantarillas en los puntos bajos del perfil.")
    w(f"- Pendiente transversal del espaldón con quiebre máximo de {C.max_quiebre_espaldon * 100:.0f} % respecto a la calzada en el lado alto de las curvas.\n")
    w("## 5. Movimiento de tierras\n")
    w(f"Áreas medidas a subrasante (bajo {C.espesor_pavimento:.2f} m de pavimento); volúmenes por áreas extremas medias.\n")
    w("| Concepto | Volumen (m³) |\n|---|---|")
    w(f"| Corte | {tc:,.0f} |\n| Relleno compactado | {tr:,.0f} |\n| Relleno × factor {C.factor_relleno:.2f} (corte requerido) | {tr * C.factor_relleno:,.0f} |")
    bal = tc - tr * C.factor_relleno
    w(f"| {'Sobrante a botadero' if bal > 0 else 'Material de préstamo'} | {abs(bal):,.0f} |\n")
    w("Detalle por estación en `tablas/volumenes_por_estacion.csv`; diagrama de masas en la última hoja de `planos_carretera.pdf`.\n")
    w("## 6. Archivos y uso en Civil 3D\n")
    w("| Archivo | Contenido | Uso en Civil 3D |\n|---|---|---|")
    for a, b, c in (("salidas/carretera.xml", "LandXML 1.2: superficies Terreno y Diseño, eje, perfil de terreno y rasante", "Insertar › LandXML (crea superficies, alineamiento y perfiles)"),
                    ("salidas/carretera.dxf", "Planta 3D (eje, bordes, chaflanes, cunetas), curvas de nivel, perfil y secciones c/100 m", "Abrir o XREF; capas con prefijo C-"),
                    ("datos/nube_puntos_suelo.las", "Nube de puntos clasificada (suelo)", "Insertar › Nube de puntos (ReCap) › Crear superficie desde nube"),
                    ("datos/nube_puntos_PNEZD.csv", "Puntos PNEZD", "Insertar › Puntos desde archivo (formato PNEZD coma)"),
                    ("salidas/planos_carretera.pdf", "Planta, sección típica, perfil, secciones y diagrama de masas", "Impresión"),
                    ("salidas/tablas/*.csv", "Curvas, PVI, peralte y volúmenes", "Hojas de cálculo")):
        w(f"| `{a}` | {b} | {c} |")
    w("\nPara reconstruir el **corredor nativo** (ensamblaje con subensamblajes *LaneOutsideSuper*, *ShoulderExtendSubbase*, "
      "*BasicSideSlopeCutDitch* y *MedianDepressedShoulderExt*/barrera) use `receta_civil3d_mcp.md` con el servidor civil3d-mcp.\n")
    w("## 7. Limitaciones\n")
    w("- Diseño geométrico preliminar (anteproyecto). No sustituye estudios de tránsito, pavimentos, hidrología/hidráulica, geotecnia ni seguridad vial.")
    w("- Los cruces de quebrada con rellenos altos deben evaluarse como puentes o alcantarillas de cajón.")
    w("- La distancia de visibilidad en curvas horizontales con corte debe verificarse (despeje lateral M = R[1 − cos(28.65·S/R)]).")
    with open(os.path.join(out, "memoria_de_calculo.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def receta(C, pis, pvis, out, eje):
    """Receta paso a paso para reconstruir el proyecto nativo en Civil 3D con el servidor civil3d-mcp."""
    import json
    pv = []
    for p in pvis:
        pv.append([round(p["st"], 3), round(p["cota"], 3)] + ([p["L"]] if p["L"] else []))
    asm = []
    for side in ("left", "right"):
        asm += [
            {"class": "LinkWidthAndSlope", "side": side, "name": f"Barrera ½ {side}", "parameters": {"Width": C.barrera / 2, "Slope": 0}},
            {"class": "LinkWidthAndSlope", "side": side, "name": f"Espaldón interior {side}", "parameters": {"Width": C.espaldon_int, "Slope": -C.bombeo * 100}},
            {"class": "LaneSuperelevationAOR", "side": side, "name": f"Calzada 2 carriles {side}",
             "parameters": {"Width": C.carril * C.n_carriles_sentido, "Default Slope": -C.bombeo * 100,
                            "Pave1 Depth": 0.05, "Pave2 Depth": 0.05, "Base Depth": 0.20, "Subbase Depth": 0.30}},
            {"class": "ShoulderExtendSubbase", "side": side, "name": f"Espaldón exterior {side}",
             "parameters": {"Shoulder Width": C.espaldon_ext, "Shoulder Slope": -C.pend_espaldon * 100}},
            {"class": "BasicSideSlopeCutDitch", "side": side, "name": f"Talud 1:2 con cuneta {side}",
             "parameters": {"Cut Slope": C.talud_corte, "Fill Slope": C.talud_relleno,
                            "Foreslope Slope": C.cuneta_talud_int, "Foreslope Width": C.cuneta_prof * C.cuneta_talud_int,
                            "Bottom Width": C.cuneta_fondo}},
        ]
    J = lambda o: "```json\n" + json.dumps(o, ensure_ascii=False, indent=1) + "\n```"
    L = [f"# Receta Civil 3D (civil3d-mcp) - {C.nombre}\n",
         "Pida a Claude (con el servidor **civil3d-mcp** conectado y Civil 3D abierto) que ejecute estos pasos, "
         "o ejecútelos a mano con los comandos indicados. Las rutas son de su equipo: copie la carpeta del proyecto, p. ej. a `C:\\Proyectos\\carretera-4-carriles`.\n",
         "## 0. Dibujo y sistema de coordenadas", J({"tool": "set_coordinate_system", "args": {"code": "CR05-CRTM05"}}),
         "*(Use `search_coordinate_systems` con \"CRTM\" si el código difiere.)*\n",
         "## 1. Superficie de terreno desde la nube de puntos",
         "Opción A, nube LAS (recomendada con levantamiento real): Insertar › Nube de puntos › `datos/nube_puntos_suelo.las`, "
         "luego *Crear superficie desde nube de puntos* con filtro **clase 2 (suelo)**.\n\nOpción B, puntos COGO + superficie:",
         J({"tool": "import_points", "args": {"path": "C:/Proyectos/carretera-4-carriles/datos/nube_puntos_PNEZD.csv",
                                               "format": "PNEZD (comma delimited)", "point_group": "TN"}}),
         J({"tool": "create_surface", "args": {"name": "Terreno"}}),
         J({"tool": "add_surface_points", "args": {"surface": "Terreno", "point_groups": ["TN"]}}),
         "Opción C, directamente desde el LandXML del proyecto:",
         J({"tool": "create_surface_from_file", "args": {"path": "C:/Proyectos/carretera-4-carriles/salidas/carretera.xml",
                                                         "landxml_surface": "Terreno", "name": "Terreno"}}),
         "## 2. Eje (alineamiento horizontal)",
         J({"tool": "create_alignment_from_pis", "args": {"name": "Eje Principal", "pis": [[x, y] for x, y in pis], "radius": C.radio}}),
         "Peralte (manual, no expuesto en la API pública del MCP): seleccione el eje › *Peralte › Calcular/Editar* › "
         f"Tipo de vía **Dividida, ejes en el borde interior**, 2 carriles por calzada, norma AASHTO 2011 Metric, e_max {C.e_max * 100:.0f} %, "
         f"V = {C.v_diseno:.0f} km/h, 2/3 de transición en tangente. Compare con `salidas/tablas/peralte.csv`.\n",
         "## 3. Perfiles",
         J({"tool": "create_surface_profile", "args": {"alignment": "Eje Principal", "surface": "Terreno", "name": "TN - Eje"}}),
         J({"tool": "create_layout_profile", "args": {"alignment": "Eje Principal", "name": "Rasante", "pvis": pv}}),
         J({"tool": "create_profile_view", "args": {"alignment": "Eje Principal", "x": 520000, "y": 1028000}}),
         "## 4. Ensamblaje (sección típica 4 carriles, mediana con barrera, taludes 1:2 y cunetas)",
         "Los nombres de parámetros son los del catálogo métrico estándar; confirme con `get_assembly_info` y corrija con "
         "`set_subassembly_parameters` si su versión usa otros. En la barrera puede sustituir el primer enlace por *MedianConstantSlopeWithBarrier*.",
         J({"tool": "create_assembly", "args": {"name": "4 carriles dividida AASHTO", "x": 520000, "y": 1030000, "components": asm}}),
         "## 5. Obra lineal y superficie de diseño",
         J({"tool": "create_corridor", "args": {"alignment": "Eje Principal", "profile": "Rasante", "assembly": "4 carriles dividida AASHTO",
                                                "name": "Carretera 4 carriles", "frequency": 10, "frequency_curves": 5, "target_surface": "Terreno"}}),
         J({"tool": "create_corridor_surface", "args": {"corridor": "Carretera 4 carriles", "name": "Diseño - Rasante", "link_codes": ["Top"]}}),
         J({"tool": "create_corridor_surface", "args": {"corridor": "Carretera 4 carriles", "name": "Diseño - Subrasante", "link_codes": ["Datum"]}}),
         "## 6. Secciones transversales y volúmenes",
         J({"tool": "create_sample_lines", "args": {"alignment": "Eje Principal", "group_name": "Secciones c/20 m", "interval": C.intervalo_secciones,
                                                    "left_width": 80, "right_width": 80}}),
         J({"tool": "create_section_views", "args": {"alignment": "Eje Principal", "group": "Secciones c/20 m", "x": 520000, "y": 1024000,
                                                     "columns": 8, "spacing_x": 200, "spacing_y": 90}}),
         J({"tool": "earthwork_by_sections", "args": {"alignment": "Eje Principal", "existing_surface": "Terreno", "design_surface": "Diseño - Subrasante",
                                                      "interval": C.intervalo_secciones, "left_width": 80, "right_width": 80, "fill_factor": C.factor_relleno}}),
         J({"tool": "compute_volumes", "args": {"base_surface": "Terreno", "comparison_surface": "Diseño - Subrasante", "name": "Volumen TN-Subrasante"}}),
         J({"tool": "save_drawing", "args": {"path": "C:/Proyectos/carretera-4-carriles/carretera_4_carriles.dwg"}}),
         f"\nResultado esperado: eje de {eje.largo:,.2f} m y volúmenes comparables a `salidas/tablas/volumenes_por_estacion.csv` "
         "(diferencias pequeñas por la discretización del corredor y el modelo de peralte de Civil 3D).\n"]
    with open(os.path.join(out, "receta_civil3d_mcp.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))
