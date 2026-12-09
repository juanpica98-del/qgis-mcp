# Costa Rica: mapa satelital georreferenciado

Imagen **Copernicus Sentinel-2 L2A** en color natural (bandas 4-3-2) sin nubes: mediana de los píxeles
despejados (máscara SCL) de 220 escenas del **4 de septiembre al 8 de diciembre de 2026**, resolución 160 m,
en proyección oficial **CRTM05 (EPSG:5367)**. Papel Carta horizontal, escala 1:2 250 000.

| Archivo | Para qué |
|---|---|
| `costa_rica_satelital_carta.pdf` | **Imprimir**. PDF georreferenciado (GeoPDF), 300 ppp |
| `costa_rica_satelital_carta.tif` + `.tfw` | Página como GeoTIFF (CRTM05) |
| `costa_rica_satelital.qgz` | Proyecto QGIS con la composición «Costa Rica satelital» |
| `datos/sentinel2_rgb_crtm05.tif` | Imagen de color natural (8 bits + alfa) para usar en cualquier SIG |
| `datos/sentinel2_reflectancia_crtm05.tif` | Reflectancia ×10000+1 (B4, B3, B2) y nº de observaciones válidas |
| `datos/sentinel2_escenas.json` | Escenas usadas por mosaico MGRS |

## Imprimir
Abra el PDF › **Ctrl + P** › papel **Carta**, orientación **horizontal**, tamaño **real / 100 %**
(no «ajustar», para conservar la escala) › a color. Desde QGIS: abra el `.qgz` › Proyecto › Diseños ›
«Costa Rica satelital» › Imprimir.

## Regenerar con imágenes más recientes
```bash
python3 compuesto_sentinel2.py --ne ruta/ne_10m_admin_0_countries.shp --desde 2026-09-01 --rehacer
python3 mapa_satelital_cr.py      # usa ../costa-rica (límites, localidades, rótulos)
```
Contiene datos modificados de Copernicus Sentinel (2026), ESA.
