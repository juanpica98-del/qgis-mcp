# Memoria de cálculo - Carretera de 4 carriles - Pérez Zeledón (demostración)

**Clasificación:** Arterial rural dividida, 4 carriles (2 por sentido), terreno ondulado  
**Norma:** AASHTO, *A Policy on Geometric Design of Highways and Streets* (Green Book, 7.ª ed. 2018), sistema métrico  
**Sistema de coordenadas:** CR05 / CRTM05 (EPSG:5367), cotas ortométricas  
**Terreno:** nube de DEMOSTRACIÓN generada desde SRTM 1" (no es un levantamiento real); 308,593 puntos de suelo, modelo TIN (Delaunay)

> **Importante:** el terreno de este ejemplo es una nube de puntos *de demostración* derivada del modelo SRTM 1" (resolución ~30 m, incluye dosel). Para un proyecto real sustituya la nube por el levantamiento LiDAR/fotogramétrico clasificado (`python disenar_carretera.py --nube su_nube.las --pis "..."`) y valide con topografía de campo.

## 1. Criterios de diseño (AASHTO 2018)

| Parámetro | Valor | Referencia |
|---|---|---|
| Velocidad de diseño | 80 km/h | Cap. 2 / 7 - arterial rural, terreno ondulado |
| Peralte máximo e_max | 8 % | Cap. 3, sección 3.3.3 |
| Fricción lateral f_max | 0.14 | Cap. 3, tabla 3-7 |
| Radio mínimo R = V²/127(e+f) | 229.1 m → adoptado 450 m | Cap. 3, ec. 3-8 |
| Distancia de visibilidad de parada | 130 m | Cap. 3, tabla 3-1 |
| K mínimo cresta / columpio | 26 / 30 | Cap. 3, tablas 3-34 y 3-36 |
| Longitud mínima de curva vertical 0.6 V | 48 m | Cap. 3, sección 3.4.6 |
| Pendiente máxima | 5 % | Cap. 7, tabla 7-2 (arterial rural, ondulado, 80 km/h) |
| Gradiente relativo máx. de borde Δ | 0.56 % | Cap. 3, tabla 3-15 |
| Ancho de carril | 3.60 m × 4 carriles | Cap. 4 / 7 |
| Espaldón exterior / interior | 2.40 m / 1.20 m | Cap. 4 / 8 (arterial dividida) |
| Mediana | 3.00 m con barrera de concreto | Cap. 4.11 / 8 |
| Bombeo calzada / espaldón | 2 % / 4 % | Cap. 4.2 |
| Taludes de corte y relleno | 1V:2H | Requerimiento del proyecto; Cap. 4.6 y Roadside Design Guide |
| Cuneta | trapecial, h = 1.00 m, b = 1.00 m, talud interior 1V:2H | Cap. 4.8 |

Ancho de corona: 22.20 m (2 × [1.20 + 2×3.60 + 2.40] + barrera 0.60).

## 2. Alineamiento horizontal

Longitud del eje: **7,858.41 m** (0+000.00 a 7+858.41), 3 curvas circulares simples.

| Curva | Giro | Δ (°) | R (m) | T (m) | L (m) | E (m) | PC | PT | R ≥ Rmín |
|---|---|---|---|---|---|---|---|---|---|
| PI-1 | derecha | 26.1548 | 450 | 104.53 | 205.42 | 11.98 | 2+022.67 | 2+228.09 | Cumple |
| PI-2 | izquierda | 26.3052 | 450 | 105.15 | 206.60 | 12.12 | 4+220.68 | 4+427.28 | Cumple |
| PI-3 | derecha | 25.9052 | 450 | 103.50 | 203.46 | 11.75 | 6+457.49 | 6+660.95 | Cumple |

### Peralte (AASHTO, método 5; 2/3 de la transición en tangente)

e = e_max·[2(Rmín/R) − (Rmín/R)²]; Lr = w·n·e/Δ·b_w con w = 3.6 m, n = 2, b_w = 0.75; Lt = (e_NC/e)·Lr. Cada calzada gira alrededor de su borde interior (junto a la mediana).

| Curva | e (%) | Lr (m) | Lt (m) | Bombeo normal | Peralte total | Peralte total | Bombeo normal |
|---|---|---|---|---|---|---|---|
| PI-1 | 6.1 | 60 | 19.67 | 1+963.00 | 2+042.67 | 2+208.09 | 2+287.77 |
| PI-2 | 6.1 | 60 | 19.67 | 4+161.01 | 4+240.68 | 4+407.28 | 4+486.95 |
| PI-3 | 6.1 | 60 | 19.67 | 6+397.82 | 6+477.49 | 6+640.95 | 6+720.62 |

## 3. Alineamiento vertical (perfil longitudinal)

Rasante optimizada (SLSQP con restricciones): minimiza el movimiento de tierras estimado con la sección típica y el desbalance corte / relleno×factor, con pendientes ≤ 5 %, curvas verticales parabólicas con K ≥ K mínimo y L ≥ 48 m.

| PVI | Estación | Cota | g entrada (%) | g salida (%) | A (%) | Tipo | L (m) | K | K mín | Verif. |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0+000.00 | 624.67 |  | 2.28 |  |  |  |  |  |  |
| 1 | 0+392.92 | 633.63 | 2.28 | 4.90 | 2.62 | columpio | 80 | 30.5 | 30 | Cumple |
| 2 | 0+785.84 | 652.88 | 4.90 | -1.90 | -6.79 | cresta | 180 | 26.5 | 26 | Cumple |
| 3 | 1+178.76 | 645.43 | -1.90 | 4.90 | 6.80 | columpio | 210 | 30.9 | 30 | Cumple |
| 4 | 2+750.44 | 722.44 | 4.90 | 4.08 | -0.82 | cresta | 50 | 61.2 | 26 | Cumple |
| 5 | 3+143.36 | 738.48 | 4.08 | -2.23 | -6.32 | cresta | 170 | 26.9 | 26 | Cumple |
| 6 | 3+536.28 | 729.70 | -2.23 | -2.87 | -0.63 | cresta | 50 | 79.2 | 26 | Cumple |
| 7 | 3+929.21 | 718.44 | -2.87 | -4.23 | -1.36 | cresta | 50 | 36.7 | 26 | Cumple |
| 8 | 4+322.13 | 701.82 | -4.23 | -1.52 | 2.71 | columpio | 90 | 33.2 | 30 | Cumple |
| 9 | 4+715.05 | 695.84 | -1.52 | 1.29 | 2.81 | columpio | 90 | 32.0 | 30 | Cumple |
| 10 | 5+107.97 | 700.90 | 1.29 | 2.04 | 0.76 | columpio | 50 | 66.1 | 30 | Cumple |
| 11 | 5+500.89 | 708.93 | 2.04 | -0.53 | -2.58 | cresta | 70 | 27.2 | 26 | Cumple |
| 12 | 5+893.81 | 706.84 | -0.53 | 1.08 | 1.62 | columpio | 50 | 30.9 | 30 | Cumple |
| 13 | 6+286.73 | 711.10 | 1.08 | -0.50 | -1.59 | cresta | 50 | 31.5 | 26 | Cumple |
| 14 | 6+679.65 | 709.13 | -0.50 | -4.90 | -4.40 | cresta | 120 | 27.3 | 26 | Cumple |
| 15 | 7+072.57 | 689.87 | -4.90 | -1.59 | 3.32 | columpio | 100 | 30.2 | 30 | Cumple |
| 16 | 7+465.49 | 683.64 | -1.59 | 0.07 | 1.65 | columpio | 50 | 30.3 | 30 | Cumple |
| 17 | 7+858.41 | 683.90 | 0.07 |  |  |  |  |  |  |  |

Pendiente máxima: **4.90 %** (Cumple); mínima: 0.07 %. Curvas verticales: Cumple con K mínimo.

**Longitud crítica de pendiente (AASHTO Cap. 3.4.2):** para un camión de 120 kg/kW y reducción de 15 km/h, la longitud crítica en pendientes de 4-5 % es de unos 230-300 m. Tramos en ascenso que la superan: 0+392.92–0+785.84 (+4.90 %), 1+178.76–2+750.44 (+4.90 %), 2+750.44–3+143.36 (+4.08 %). Evaluar **carril de ascenso** (Cap. 3.4.3) según el volumen de camiones.

Tramos con pendiente < 0.5 %: 7+465.49–7+858.41. En corte, dar a la cuneta pendiente propia (perfil de cuneta independiente) o revestirla.

## 4. Secciones transversales, taludes y cunetas

Secciones cada 20 m y en PC/PT (400 secciones). En **corte** la sección lleva cuneta trapecial a cada lado (talud interior 1:2, fondo 1.00 m, 1.00 m bajo el borde del espaldón) y contratalud 1V:2H hasta el chaflán; en **relleno**, talud 1V:2H desde el borde del espaldón hasta el terreno.

- Altura máxima de talud de corte: **27.4 m**; de relleno: **24.0 m**.
- Secciones con relleno > 3 m: 153. AASHTO/Roadside Design Guide: un talud 1:2 **no es recuperable**; colocar **defensa metálica (guardavía)** en esos tramos, o tender el talud a 1:4 donde haya espacio.
- Cortes con más de 10 m de altura (49 secciones): requieren estudio geotécnico; prever bermas de 3 m cada 7-10 m de altura.
- Cunetas: verificar capacidad hidráulica (Manning) con el caudal de diseño; descargar a alcantarillas en los puntos bajos del perfil.
- Pendiente transversal del espaldón con quiebre máximo de 8 % respecto a la calzada en el lado alto de las curvas.

## 5. Movimiento de tierras

Áreas medidas a subrasante (bajo 0.60 m de pavimento); volúmenes por áreas extremas medias.

| Concepto | Volumen (m³) |
|---|---|
| Corte | 1,326,673 |
| Relleno compactado | 1,037,760 |
| Relleno × factor 1.20 (corte requerido) | 1,245,312 |
| Sobrante a botadero | 81,361 |

Detalle por estación en `tablas/volumenes_por_estacion.csv`; diagrama de masas en la última hoja de `planos_carretera.pdf`.

## 6. Archivos y uso en Civil 3D

| Archivo | Contenido | Uso en Civil 3D |
|---|---|---|
| `salidas/carretera.xml` | LandXML 1.2: superficies Terreno y Diseño, eje, perfil de terreno y rasante | Insertar › LandXML (crea superficies, alineamiento y perfiles) |
| `salidas/carretera.dxf` | Planta 3D (eje, bordes, chaflanes, cunetas), curvas de nivel, perfil y secciones c/100 m | Abrir o XREF; capas con prefijo C- |
| `datos/nube_puntos_suelo.las` | Nube de puntos clasificada (suelo) | Insertar › Nube de puntos (ReCap) › Crear superficie desde nube |
| `datos/nube_puntos_PNEZD.csv` | Puntos PNEZD | Insertar › Puntos desde archivo (formato PNEZD coma) |
| `salidas/planos_carretera.pdf` | Planta, sección típica, perfil, secciones y diagrama de masas | Impresión |
| `salidas/tablas/*.csv` | Curvas, PVI, peralte y volúmenes | Hojas de cálculo |

Para reconstruir el **corredor nativo** (ensamblaje con subensamblajes *LaneOutsideSuper*, *ShoulderExtendSubbase*, *BasicSideSlopeCutDitch* y *MedianDepressedShoulderExt*/barrera) use `receta_civil3d_mcp.md` con el servidor civil3d-mcp.

## 7. Limitaciones

- Diseño geométrico preliminar (anteproyecto). No sustituye estudios de tránsito, pavimentos, hidrología/hidráulica, geotecnia ni seguridad vial.
- Los cruces de quebrada con rellenos altos deben evaluarse como puentes o alcantarillas de cajón.
- La distancia de visibilidad en curvas horizontales con corte debe verificarse (despeje lateral M = R[1 − cos(28.65·S/R)]).
