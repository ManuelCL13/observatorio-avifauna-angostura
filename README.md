# Observatorio Inteligente de Avifauna — Parque Angostura (Colbún)

Estación interactiva para el Centro de Visitantes del Parque Angostura: muestra en vivo la cámara del humedal, **reconoce las aves con inteligencia artificial** y permite al visitante tocarlas en una consola táctil para conocer su ficha, escuchar su canto y jugar un quiz. Funciona **100 % local, sin internet**.

Proyecto de Título · INACAP 2026 · Manuel Arias (líder e integración), Diego Aguilera (IA y video) y Michael León (interfaz y experiencia de usuario).

![Consola táctil del observatorio](docs/img/consola.png)

## Qué hace

- **Video en vivo con IA:** detecta y rotula las 8 aves de la guía (cisne de cuello negro, gaviota de Franklin, huala, pato cuchara, pato jergón, pato rana de pico delgado, tagua común y yeco). Las demás se muestran como "Ave del humedal". En las bandadas pone una sola etiqueta por especie ("Tagua común × 3").
- **Consola táctil:** fichas con foto, datos y canto, una guía de aves, el quiz de la mascota Quíbar y los avistamientos del día.
- **Accesibilidad (WCAG 2.1 AA):** español e inglés, alto contraste, botones grandes y **lectura en voz alta** con voz sintética local (Piper).
- **Contingencia:** si se corta la cámara, en menos de 3 s cambia a un video de respaldo con un aviso visible, y vuelve solo cuando regresa la señal.
- **Panel de administración** con contraseña: fichas, quiz, video de contingencia, cuentas, respaldos y bitácora de cambios, sin tocar código.
- **Pensado para funcionar solo:** respaldo diario de la base de datos, supervisor que reabre el programa si se cae y vuelta al inicio tras 60 s sin uso.

## Estado del proyecto (16-12-2026)

- **Terminado:** video en vivo con contingencia, reconocimiento de las 8 aves (mAP50 de 0,903 en fotos de prueba), consola táctil, lectura en voz alta, panel de administración y versiones portables.
- **Medido en la Jetson:** 23 a 25 FPS de IA en sesiones cortas (meta: 15).
- **Probado con usuarios:** 6 personas, 86 % de las tareas logradas sin ayuda (meta: 80 %).
- **Pendiente:** jornada de 8 h en la Jetson, conexión con la cámara del parque, modo kiosco en Linux, prueba de la lectura en voz alta en la Jetson, e instalación y aceptación con Colbún.

## Equipos

| Uso | Equipo | Motor de IA |
|---|---|---|
| Producción (sala del parque) | NVIDIA Jetson Orin Nano Super, Linux ARM (JetPack) | PyTorch CUDA (TensorRT como mejora) |
| Desarrollo y pruebas | PC o notebook con Windows 10/11, sin GPU NVIDIA | OpenVINO (CPU o GPU integrada) |

## Probarlo sin instalar nada

Hay **versiones portables** que no instalan nada en el equipo y no necesitan internet:

- **Windows:** descomprimir la carpeta y hacer doble clic en `1 - Iniciar Observatorio.bat`.
- **Jetson:** ejecutar `instalar.sh` y abrir el programa desde el menú de aplicaciones ("Observatorio - …").

Traen el modelo entrenado, las voces y los videos de demostración. No están en este repositorio por su tamaño: **pídanlas al equipo**.

## Instalar desde el código

### Requisitos

- Windows 10/11 o Linux x86_64.
- [uv](https://docs.astral.sh/uv/), que instala Python 3.12 y todas las dependencias.
- Git.
- Internet solo para la instalación y para descargar el modelo, las voces y los videos. El programa después funciona sin conexión.

### Pasos

Los comandos son para PowerShell (Windows); en Linux, cambiar `Copy-Item` por `cp`.

```powershell
git clone https://github.com/ManuelCL13/observatorio-avifauna-angostura.git
cd observatorio-avifauna-angostura

# 1. Dependencias (PyTorch CPU + OpenVINO)
uv sync --extra cpu

# 2. Configuración del equipo (no se versiona)
Copy-Item config.example.toml config.toml

# 3. Modelo de IA genérico (detecta "ave", sin especie) exportado a OpenVINO
uv run python scripts/export_model.py

# 4. Voces para la lectura en voz alta (opcional: sin ellas no aparece el botón del parlante)
uv run python -m piper_tts.download_voices es_MX-claude-high en_US-amy-medium --data-dir models/voices

# 5. Videos de demostración: cámara simulada y contingencia (descarga y arma, uso académico)
uv run --group tools python scripts/build_videos.py

# 6. Ejecutar
uv run python -m observatorio
```

La primera vez crea la base de datos (`data/`) y carga las fichas y el quiz de `seed/`. Al tocar el **candado** de la consola, la primera vez pide crear la cuenta del administrador; también se puede crear con `uv run python scripts/create_admin.py`.

### El modelo de especies

El modelo entrenado con las 8 aves (`modelo_aves9_yolo11s.pt`, YOLO11s) **no está en git** por su tamaño; está en los portables o se pide al equipo. Para usarlo:

1. Copiarlo a `models/weights/`.
2. Exportarlo: `uv run python scripts/export_model.py --model modelo_aves9_yolo11s.pt`.
3. En `config.toml`, sección `[vision]`:
   ```toml
   weights = "models/weights/modelo_aves9_yolo11s_openvino_model"
   classes = []
   ```

Cómo se armó el dataset y se entrenó: carpeta `training/`.

### Otras formas de probar

- **Sin modelo:** en `config.toml`, `vision.backend = "fake"` dibuja aves sintéticas sobre el video.
- **Con la cámara del equipo:** `video.source = "webcam"`.
- **Con una cámara IP o la Dahua del parque:** `video.source = "rtsp"` y `video.rtsp_url`.

Todas las opciones están comentadas en `config.example.toml` (desarrollo) y `config.prod.example.toml` (parque).

### Teclas de prueba (con `debug = true`)

| Tecla | Acción |
|---|---|
| F8 | Muestra u oculta los datos técnicos sobre el video (FPS, estado de la IA, % de confianza) |
| F9 | Simula un corte de cámara (contingencia); otra vez F9 vuelve |
| F10 | Con 2 pantallas, simula tener una sola (video y consola juntos) |
| F11 | Consola a pantalla completa |

## Pruebas y calidad

```powershell
uv run pytest                                 # todas las pruebas (no necesitan GPU, red ni videos)
uv run ruff check .; uv run ruff format --check .
uv run mypy src
```

Son **425 pruebas**. Si no se armaron los videos de demostración (paso 5), una se omite porque necesita esas herramientas.

## Estructura

| Carpeta | Contenido |
|---|---|
| `src/observatorio/video/` | Captura del video (RTSP, cámara web, video de prueba) y supervisor de contingencia |
| `src/observatorio/vision/` | Detección (YOLO con PyTorch u OpenVINO), seguimiento y avistamientos |
| `src/observatorio/ui/` | Interfaz PySide6: video, consola táctil (`console/`), panel admin (`admin/`) y tema visual |
| `src/observatorio/services/` | Audio, voz, respaldos, contingencia y anuncios |
| `src/observatorio/data/` | Base de datos SQLite (SQLAlchemy), repositorios y carga de semillas |
| `src/observatorio/core/` | Estado de la app, inactividad, idioma y lógica del quiz |
| `src/observatorio/kiosk/`, `launcher/` | Modo kiosco y supervisor que reabre el programa |
| `seed/` | Fichas, quiz, fotos y cantos iniciales (créditos en `seed/media/CREDITS.md`) |
| `locales/` | Textos de la interfaz en español e inglés |
| `migrations/` | Migraciones de la base de datos (Alembic) |
| `scripts/` | Exportar modelo, crear admin, respaldos, videos, prueba larga, arranque automático |
| `training/` | Dataset, revisión de etiquetas y kit de entrenamiento del modelo de especies |
| `tests/` | Pruebas automáticas (pytest y pytest-qt) |

## Documentación

- [`PROJECT_SPECIFICATION.md`](PROJECT_SPECIFICATION.md): especificación completa y requisitos.
- [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md): arquitectura y decisiones técnicas.
- [`docs/PLAN_IMPLEMENTACION.md`](docs/PLAN_IMPLEMENTACION.md): fases y criterios de aceptación.
- [`docs/VIDEOS.md`](docs/VIDEOS.md): fuentes de los videos de demostración.

## Licencias y uso

Proyecto académico. Antes de un uso comercial por Colbún hay que revisar:

- **Ultralytics YOLO** usa licencia **AGPL-3.0**: requiere la licencia empresarial o cambiar de modelo.
- **piper-tts** usa **GPL-3.0**. La voz `es_MX-claude-high` es Apache 2.0; la licencia de `en_US-amy-medium` no está clara y hay que reemplazarla.
- **Videos de demostración:** fragmentos de YouTube, solo para uso académico (fuentes en `docs/VIDEOS.md`).
- **Cantos de xeno-canto** con licencia CC BY-NC-SA. Fotos y demás cantos con licencia libre y crédito en `seed/media/CREDITS.md`.
- **Tipografía Montserrat:** licencia OFL (`assets/fonts/OFL.txt`).
- **Logo:** marca Colbún, usada con fines académicos.
