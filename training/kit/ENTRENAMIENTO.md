# Entrenamiento del detector de aves — PC con GPU NVIDIA

Paquete listo para entrenar el modelo de especies del Observatorio (Fase 9) en un PC con tarjeta
NVIDIA (probado para GTX 1650 Super, 4 GB). No hay que instalar nada a mano: los `.bat` instalan
todo la primera vez.

## Qué trae

| Archivo / carpeta | Qué es |
|---|---|
| `1 - Probar instalacion.bat` | Instala todo y hace una prueba de 1-3 minutos |
| `2 - Entrenar.bat` | El entrenamiento completo (varias horas) |
| `dataset/` | Fotos y recuadros revisados, separados en `train` (80 %), `val` (10 %) y `test` (10 %) |
| `dataset/manifiesto.csv` | Qué foto quedó en qué grupo · `descartadas.csv`: las que no entraron y por qué |
| `dataset/fuentes/` | Autor y licencia de cada foto (registro obligatorio, no borrar) |
| `yolo11s.pt` | Modelo base (YOLO11 small, preentrenado en COCO) desde el que se parte |
| `entrenar.py`, `pyproject.toml`, `uv.lock` | El programa y sus versiones exactas |

## Antes de empezar (una vez)

1. **Actualizar el driver de NVIDIA** con la NVIDIA App o desde nvidia.com/drivers, y reiniciar.
2. **Descomprimir el .zip en una ruta corta y local**, por ejemplo `C:\Entrenamiento aves\`. No dentro
   de OneDrive, Escritorio sincronizado ni un pendrive (se escribe mucho en disco).
3. Tener **unos 15 GB libres** e **internet** (solo la primera vez: baja uv, Python y PyTorch con CUDA,
   unos 3 GB).
4. Dejar el PC **enchufado**. El programa evita que Windows se suspenda mientras entrena; la pantalla
   sí puede apagarse.

## Pasos

1. Doble clic en **`1 - Probar instalacion.bat`**. La primera vez tarda varios minutos en instalar.
   Debe mostrar el nombre de la GPU (`GPU: NVIDIA GeForce GTX 1650 SUPER · 4.0 GB`) y terminar con
   **`PRUEBA OK`**. Si dice `ERROR`, ver *Problemas* más abajo.
2. Doble clic en **`2 - Entrenar.bat`** y dejarlo trabajando. **No cerrar la ventana negra.**
   - Duración: si el paquete trae `ajustes.json` con `"horas"`, entrena **como máximo esas horas**
     (Ultralytics reparte las épocas para terminar a tiempo; tras la primera época ajusta el total).
     Sin ese tope: hasta 120 épocas, 4 a 6 horas en la GTX 1650 Super con ~2400 fotos.
   - Cada línea `x/N` es una época. La columna que importa es **mAP50** de la validación (se
     muestra al final de cada época): sube rápido al principio y luego se estabiliza.
3. Al terminar aparece **`LISTO`** con una tabla de resultados por especie.

**Si se corta** (apagón, cierre de la ventana, reinicio de Windows): volver a abrir
`2 - Entrenar.bat`. Sigue desde la última época guardada, no parte de cero.

## Qué traer de vuelta al PC del proyecto

- `<nombre>_yolo11s.pt` (por ejemplo `modelo_aves9_yolo11s.pt`; el nombre sale de `ajustes.json`)
  — **el modelo entrenado** (lo importante, ~20 MB)
- `RESULTADOS.txt` — precisión por especie en las fotos de prueba
- La carpeta `resultados/` — gráficos (curvas, matriz de confusión, ejemplos de detecciones)

Con eso, en el PC del proyecto se exporta a OpenVINO y se prueba en el kiosco.

## Avisos normales (no son errores)

- `AMP checks skipped ⚠️ ... GTX 1650` o similar: las GTX 16xx tienen problemas con media precisión,
  así que Ultralytics entrena en precisión completa. Es más lento pero correcto.
- `WARNING ⚠️ no labels found` para algunas clases: alguna clase definida no trae fotos en esa
  división. Revisar `DATASET.txt` si el paquete lo trae.
- `... images, N backgrounds`: fotos sin aves (agua, plantas, insectos) a propósito: enseñan al
  modelo a no ver aves donde no las hay.
- `AutoBatch: ... batch-size 8` (o parecido): elige solo cuántas fotos procesa a la vez según la memoria.

## Problemas

| Mensaje | Qué hacer |
|---|---|
| `ERROR: no se encontró una GPU NVIDIA usable` | Actualizar el driver y reiniciar. Revisar que la tarjeta aparezca en el Administrador de dispositivos |
| `la GPU se quedó sin memoria` / `CUDA out of memory` | Cerrar juegos y navegadores. Abrir una consola en la carpeta (clic derecho → *Abrir en Terminal*) y escribir: `& ".\2 - Entrenar.bat" --nuevo --batch 4` |
| `No se pudo instalar uv` | Revisar internet y volver a abrir el `.bat` |
| Va muy lento (más de 10 min por época) | Revisar en el Administrador de tareas → Rendimiento que la GPU esté trabajando. Si no, avisar |

## Opciones avanzadas

Desde una consola en la carpeta del paquete: `& ".\2 - Entrenar.bat" <opciones>`

- `--nuevo`: parte de cero (el intento anterior queda en `resultados/aves_anterior_<fecha>`)
- `--modelo yolo11n`: modelo más chico y rápido (menos preciso con aves lejanas; se baja solo)
- `--horas 7` (otro tope de tiempo) · `--epocas 150` (sin tope de horas: `--horas 0`) · `--batch 8`
  · `--imgsz 640`

## Parámetros usados

YOLO11s preentrenado en COCO · imagen 640 px · hasta 120 épocas con paciencia 30 · lote automático
(~60 % de la memoria de la GPU) · aumentos de datos por defecto de Ultralytics 8.4.174 · semilla 0 ·
PyTorch 2.14.1 con CUDA 12.6. División del dataset por especie 80/10/10 con semilla 42.
