# Mapa de Costa Rica: relieve y división provincial

![Vista previa](costa_rica_vista.png)

| Archivo | Para qué sirve |
|---|---|
| `costa_rica_carta.pdf` | **Imprimir.** PDF vectorial de 300 ppp, tamaño Carta horizontal, georreferenciado (Geospatial PDF, CRTM05). |
| `costa_rica_carta.tif` + `.tfw` | Imagen georreferenciada (GeoTIFF, CRTM05) para abrirla en cualquier SIG. |
| `costa_rica.qgz` + `datos/` | Proyecto de QGIS con la composición **"Costa Rica"**, para editarlo o imprimirlo desde QGIS. |
| `mapa_costa_rica.py` | Script PyQGIS que regenera todo; descarga los datos de origen si no los encuentra. |

**Especificaciones**
- Proyección CRTM05 (EPSG:5367), datum CR05. Escala 1:2 250 000 en papel Carta (279,4 × 215,9 mm).
- Doble marco de coordenadas: CRTM05 cada 50 km (bordes izquierdo e inferior) y geográficas cada 30′ (bordes superior y derecho).
- Relieve: SRTM 1″ remuestreado a 120 m, con tintas hipsométricas y sombreado multidireccional.
- Recuadros: ubicación en América Central e Isla del Coco a 1:250 000.
- Fuentes: Natural Earth 1:10 m y NASA SRTM. Los límites son de referencia y no tienen valor legal.

## Cómo imprimirlo
**Desde el PDF:** ábrelo, elige papel **Carta** y orientación **horizontal**, y en el tamaño marca **"Tamaño real" o 100 %**.
No uses "Ajustar a la página": cambiaría la escala 1:2 250 000 impresa en el mapa.

**Desde QGIS:** abre `costa_rica.qgz`, ve a **Proyecto › Diseños de impresión › Costa Rica** y luego a **Diseño › Imprimir** (Ctrl+P).

**Desde Claude (con el MCP conectado):** *"Abre mapas/costa-rica/costa_rica.qgz y manda la composición Costa Rica a mi impresora"*.
Claude usará `load_project`, `list_printers` y `print_layout`.
