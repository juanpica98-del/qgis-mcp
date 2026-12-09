# Receta Civil 3D (civil3d-mcp) - Carretera de 4 carriles - Pérez Zeledón (demostración)

Pida a Claude (con el servidor **civil3d-mcp** conectado y Civil 3D abierto) que ejecute estos pasos, o ejecútelos a mano con los comandos indicados. Las rutas son de su equipo: copie la carpeta del proyecto, p. ej. a `C:\Proyectos\carretera-4-carriles`.

## 0. Dibujo y sistema de coordenadas
```json
{
 "tool": "set_coordinate_system",
 "args": {
  "code": "CR05-CRTM05"
 }
}
```
*(Use `search_coordinate_systems` con "CRTM" si el código difiere.)*

## 1. Superficie de terreno desde la nube de puntos
Opción A, nube LAS (recomendada con levantamiento real): Insertar › Nube de puntos › `datos/nube_puntos_suelo.las`, luego *Crear superficie desde nube de puntos* con filtro **clase 2 (suelo)**.

Opción B, puntos COGO + superficie:
```json
{
 "tool": "import_points",
 "args": {
  "path": "C:/Proyectos/carretera-4-carriles/datos/nube_puntos_PNEZD.csv",
  "format": "PNEZD (comma delimited)",
  "point_group": "TN"
 }
}
```
```json
{
 "tool": "create_surface",
 "args": {
  "name": "Terreno"
 }
}
```
```json
{
 "tool": "add_surface_points",
 "args": {
  "surface": "Terreno",
  "point_groups": [
   "TN"
  ]
 }
}
```
Opción C, directamente desde el LandXML del proyecto:
```json
{
 "tool": "create_surface_from_file",
 "args": {
  "path": "C:/Proyectos/carretera-4-carriles/salidas/carretera.xml",
  "landxml_surface": "Terreno",
  "name": "Terreno"
 }
}
```
## 2. Eje (alineamiento horizontal)
```json
{
 "tool": "create_alignment_from_pis",
 "args": {
  "name": "Eje Principal",
  "pis": [
   [
    529400.0,
    1033750.0
   ],
   [
    531350.0,
    1034600.0
   ],
   [
    533550.0,
    1034500.0
   ],
   [
    535600.0,
    1035400.0
   ],
   [
    536900.0,
    1035350.0
   ]
  ],
  "radius": 450.0
 }
}
```
Peralte (manual, no expuesto en la API pública del MCP): seleccione el eje › *Peralte › Calcular/Editar* › Tipo de vía **Dividida, ejes en el borde interior**, 2 carriles por calzada, norma AASHTO 2011 Metric, e_max 8 %, V = 80 km/h, 2/3 de transición en tangente. Compare con `salidas/tablas/peralte.csv`.

## 3. Perfiles
```json
{
 "tool": "create_surface_profile",
 "args": {
  "alignment": "Eje Principal",
  "surface": "Terreno",
  "name": "TN - Eje"
 }
}
```
```json
{
 "tool": "create_layout_profile",
 "args": {
  "alignment": "Eje Principal",
  "name": "Rasante",
  "pvis": [
   [
    0.0,
    624.67
   ],
   [
    392.921,
    633.63,
    80.0
   ],
   [
    785.841,
    652.88,
    180.0
   ],
   [
    1178.762,
    645.43,
    210.0
   ],
   [
    2750.444,
    722.44,
    50.0
   ],
   [
    3143.364,
    738.48,
    170.0
   ],
   [
    3536.285,
    729.7,
    50.0
   ],
   [
    3929.205,
    718.44,
    50.0
   ],
   [
    4322.126,
    701.82,
    90.0
   ],
   [
    4715.046,
    695.84,
    90.0
   ],
   [
    5107.967,
    700.9,
    50.0
   ],
   [
    5500.887,
    708.93,
    70.0
   ],
   [
    5893.808,
    706.84,
    50.0
   ],
   [
    6286.728,
    711.1,
    50.0
   ],
   [
    6679.649,
    709.13,
    120.0
   ],
   [
    7072.569,
    689.87,
    100.0
   ],
   [
    7465.49,
    683.64,
    50.0
   ],
   [
    7858.41,
    683.9
   ]
  ]
 }
}
```
```json
{
 "tool": "create_profile_view",
 "args": {
  "alignment": "Eje Principal",
  "x": 520000,
  "y": 1028000
 }
}
```
## 4. Ensamblaje (sección típica 4 carriles, mediana con barrera, taludes 1:2 y cunetas)
Los nombres de parámetros son los del catálogo métrico estándar; confirme con `get_assembly_info` y corrija con `set_subassembly_parameters` si su versión usa otros. En la barrera puede sustituir el primer enlace por *MedianConstantSlopeWithBarrier*.
```json
{
 "tool": "create_assembly",
 "args": {
  "name": "4 carriles dividida AASHTO",
  "x": 520000,
  "y": 1030000,
  "components": [
   {
    "class": "LinkWidthAndSlope",
    "side": "left",
    "name": "Barrera ½ left",
    "parameters": {
     "Width": 0.3,
     "Slope": 0
    }
   },
   {
    "class": "LinkWidthAndSlope",
    "side": "left",
    "name": "Espaldón interior left",
    "parameters": {
     "Width": 1.2,
     "Slope": -2.0
    }
   },
   {
    "class": "LaneSuperelevationAOR",
    "side": "left",
    "name": "Calzada 2 carriles left",
    "parameters": {
     "Width": 7.2,
     "Default Slope": -2.0,
     "Pave1 Depth": 0.05,
     "Pave2 Depth": 0.05,
     "Base Depth": 0.2,
     "Subbase Depth": 0.3
    }
   },
   {
    "class": "ShoulderExtendSubbase",
    "side": "left",
    "name": "Espaldón exterior left",
    "parameters": {
     "Shoulder Width": 2.4,
     "Shoulder Slope": -4.0
    }
   },
   {
    "class": "BasicSideSlopeCutDitch",
    "side": "left",
    "name": "Talud 1:2 con cuneta left",
    "parameters": {
     "Cut Slope": 2.0,
     "Fill Slope": 2.0,
     "Foreslope Slope": 2.0,
     "Foreslope Width": 2.0,
     "Bottom Width": 1.0
    }
   },
   {
    "class": "LinkWidthAndSlope",
    "side": "right",
    "name": "Barrera ½ right",
    "parameters": {
     "Width": 0.3,
     "Slope": 0
    }
   },
   {
    "class": "LinkWidthAndSlope",
    "side": "right",
    "name": "Espaldón interior right",
    "parameters": {
     "Width": 1.2,
     "Slope": -2.0
    }
   },
   {
    "class": "LaneSuperelevationAOR",
    "side": "right",
    "name": "Calzada 2 carriles right",
    "parameters": {
     "Width": 7.2,
     "Default Slope": -2.0,
     "Pave1 Depth": 0.05,
     "Pave2 Depth": 0.05,
     "Base Depth": 0.2,
     "Subbase Depth": 0.3
    }
   },
   {
    "class": "ShoulderExtendSubbase",
    "side": "right",
    "name": "Espaldón exterior right",
    "parameters": {
     "Shoulder Width": 2.4,
     "Shoulder Slope": -4.0
    }
   },
   {
    "class": "BasicSideSlopeCutDitch",
    "side": "right",
    "name": "Talud 1:2 con cuneta right",
    "parameters": {
     "Cut Slope": 2.0,
     "Fill Slope": 2.0,
     "Foreslope Slope": 2.0,
     "Foreslope Width": 2.0,
     "Bottom Width": 1.0
    }
   }
  ]
 }
}
```
## 5. Obra lineal y superficie de diseño
```json
{
 "tool": "create_corridor",
 "args": {
  "alignment": "Eje Principal",
  "profile": "Rasante",
  "assembly": "4 carriles dividida AASHTO",
  "name": "Carretera 4 carriles",
  "frequency": 10,
  "frequency_curves": 5,
  "target_surface": "Terreno"
 }
}
```
```json
{
 "tool": "create_corridor_surface",
 "args": {
  "corridor": "Carretera 4 carriles",
  "name": "Diseño - Rasante",
  "link_codes": [
   "Top"
  ]
 }
}
```
```json
{
 "tool": "create_corridor_surface",
 "args": {
  "corridor": "Carretera 4 carriles",
  "name": "Diseño - Subrasante",
  "link_codes": [
   "Datum"
  ]
 }
}
```
## 6. Secciones transversales y volúmenes
```json
{
 "tool": "create_sample_lines",
 "args": {
  "alignment": "Eje Principal",
  "group_name": "Secciones c/20 m",
  "interval": 20.0,
  "left_width": 80,
  "right_width": 80
 }
}
```
```json
{
 "tool": "create_section_views",
 "args": {
  "alignment": "Eje Principal",
  "group": "Secciones c/20 m",
  "x": 520000,
  "y": 1024000,
  "columns": 8,
  "spacing_x": 200,
  "spacing_y": 90
 }
}
```
```json
{
 "tool": "earthwork_by_sections",
 "args": {
  "alignment": "Eje Principal",
  "existing_surface": "Terreno",
  "design_surface": "Diseño - Subrasante",
  "interval": 20.0,
  "left_width": 80,
  "right_width": 80,
  "fill_factor": 1.2
 }
}
```
```json
{
 "tool": "compute_volumes",
 "args": {
  "base_surface": "Terreno",
  "comparison_surface": "Diseño - Subrasante",
  "name": "Volumen TN-Subrasante"
 }
}
```
```json
{
 "tool": "save_drawing",
 "args": {
  "path": "C:/Proyectos/carretera-4-carriles/carretera_4_carriles.dwg"
 }
}
```

Resultado esperado: eje de 7,858.41 m y volúmenes comparables a `salidas/tablas/volumenes_por_estacion.csv` (diferencias pequeñas por la discretización del corredor y el modelo de peralte de Civil 3D).
