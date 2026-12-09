# Carretera de 4 carriles desde nube de puntos (AASHTO 2018)

Diseño geométrico de una **arterial rural dividida de 4 carriles** a partir de una nube de puntos de terreno. Incluye
eje horizontal con peralte, perfil longitudinal, secciones transversales cada 20 m con **taludes 1V:2H** y **cunetas**,
movimiento de tierras y diagrama de masas. Las salidas se importan en Civil 3D (LandXML/DXF).

| | |
|---|---|
| Velocidad de diseño | 80 km/h, terreno ondulado |
| Sección | 2 × (1.20 espaldón int. + 2 × 3.60 carril + 2.40 espaldón ext.) + barrera 0.60 = **22.20 m de corona** |
| Bombeo | 2 % calzada, 4 % espaldón; peralte máx. 8 % |
| Radio | 450 m (mínimo AASHTO 229 m) |
| Pendiente máx. | 5 %; K cresta 26, K columpio 30 |
| Taludes | corte y relleno 1V:2H |
| Cunetas | trapeciales en corte: 1.00 m de profundidad, fondo 1.00 m, talud interior 1:2 |
| Resultado demo | eje 7 858 m, 3 curvas, 17 PVI; corte 1.33 Mm³, relleno 1.04 Mm³ (balance con factor 1.20) |

![Planta](vistas/planta.png)
![Sección típica](vistas/seccion_tipica.png)
![Perfil](vistas/perfil.png)
![Secciones](vistas/secciones.png)

## Archivos

| Archivo | Descripción |
|---|---|
| [`salidas/planos_carretera.pdf`](salidas/planos_carretera.pdf) | 15 hojas A3: planta, secciones típicas, perfil longitudinal con guitarra, secciones cada 100 m, áreas y diagrama de masas |
| [`salidas/memoria_de_calculo.pdf`](salidas/memoria_de_calculo.pdf) ([.md](salidas/memoria_de_calculo.md)) | Criterios AASHTO, curvas, peralte, PVI, verificaciones, taludes, volúmenes |
| `salidas/carretera.xml` | LandXML 1.2: superficies *Terreno* y *Diseño - Rasante*, eje, perfil de terreno y rasante. En Civil 3D: **Insertar › LandXML** |
| `salidas/carretera.dxf` | Planta 3D (eje, bordes, chaflanes, cunetas), curvas de nivel, perfil y secciones; capas `C-*` |
| [`salidas/receta_civil3d_mcp.md`](salidas/receta_civil3d_mcp.md) | Pasos para crear la obra lineal nativa (ensamblaje, corredor, secciones, volúmenes) con [civil3d-mcp](../../civil3d-mcp) |
| `salidas/tablas/*.csv` | Curvas horizontales, peralte, PVI y volúmenes por estación |
| `datos/nube_puntos_suelo.las` | Nube de puntos de terreno (clase 2) usada en el diseño |
| `datos/nube_puntos_PNEZD.csv` | La misma nube en formato PNEZD (puntos COGO) |

> **Nube de demostración.** Como no se aportó un levantamiento, la nube (308 593 puntos) se generó desde SRTM 1"
> en el valle de El General (Pérez Zeledón). SRTM tiene ~30 m de resolución e incluye el dosel, por lo que los cortes
> y rellenos altos son mayores de lo que daría un LiDAR real. Use su propia nube:

```bash
pip install numpy scipy matplotlib ezdxf laspy
python disenar_carretera.py --nube mi_levantamiento.las --pis "529400,1033750;531350,1034600;533550,1034500;535600,1035400;536900,1035350" --radio 450
```

La nube puede ser LAS/LAZ (se usan los puntos de clase 2 = suelo) o CSV/TXT PNEZD. Los PI se dan en CRTM05.
Los criterios (velocidad, anchos, taludes, cunetas, pavimento) están en la clase `Criterios` de `disenar_carretera.py`.

## Método

1. **Terreno:** triangulación de Delaunay (TIN) de los puntos de suelo.
2. **Eje:** tangentes y curvas circulares en los PI con R ≥ Rmín = V²/127(e+f).
3. **Peralte:** AASHTO método 5, `e = emax[2(Rmín/R) − (Rmín/R)²]`; transición `Lr = w·n·e/Δ·bw` (Δ = 0.56 %), 2/3 en tangente. Cada calzada gira sobre su borde junto a la mediana.
4. **Rasante:** optimización con restricciones (SLSQP). Minimiza el movimiento de tierras y el desbalance, con pendiente ≤ 5 %, curvas parabólicas con K ≥ K mínimo y L ≥ 0.6 V.
5. **Secciones:** calzada, espaldones y, por lado:
   - en corte, cuneta trapecial y contratalud 1:2 hasta el chaflán;
   - en relleno, talud 1:2 hasta el terreno.
6. **Volúmenes:** áreas a subrasante (pavimento 0.60 m) y áreas extremas medias; diagrama de masas con factor 1.20.

Es un anteproyecto. No sustituye los estudios de tránsito, pavimentos, hidrología, geotecnia y seguridad vial; la memoria señala dónde se necesitan guardavías, carril de ascenso y bermas.
