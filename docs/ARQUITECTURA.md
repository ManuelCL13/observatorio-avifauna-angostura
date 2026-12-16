# Arquitectura — Observatorio Inteligente de Avifauna

## 1. Decisiones de proyecto
| Tema | Decisión |
|---|---|
| Detector | Ultralytics YOLO (AGPL-3.0). La licencia se revisará con Colbún antes del despliegue. El detector queda detrás del Protocol `Detector` para poder reemplazarlo sin tocar el resto. |
| Modelo | Modelo propio `modelo_aves9_yolo11s` (YOLO11s, Fase 9), entrenado el 28-11-2026 con 5.092 fotos: reconoce las 8 aves de la guía más "otra ave" (mAP50 de 0,903 en las fotos de prueba). El modelo COCO preentrenado (clase `bird`, id 14), que solo dice "ave", se usó al comienzo y queda como respaldo. |
| Acceso admin | Icono de candado discreto en una esquina del panel táctil, que abre el login. |
| Entrada de texto | Teclado virtual propio (widget Qt). También acepta teclado físico USB. |
| Kiosco | Todo a nivel de usuario, sin permisos de administrador. No se bloquea Ctrl+Alt+Supr porque en sala no hay teclado. El endurecimiento a nivel de SO queda para la Fase 10 y se hace para Linux, porque el equipo definitivo es la Jetson. |
| PTZ | El joystick Dahua NKB1000 mueve la cámara directamente. El software no controla PTZ. |

## 2. Respuestas a las preguntas de la especificación (§6.2)

### 2.1 Gestor de estado
Un `AppState(QObject)` central con `Signal`s tipadas: idioma, vista activa, especie seleccionada, detecciones actuales, avistamientos del día y estado de la fuente de video. Sobre él va una capa de servicios (`AudioService`, `I18nService`, `ContentRepository`, `SightingRegistry`, `AuthService`).
- Las vistas se suscriben a señales y llaman a servicios.
- Las vistas nunca acceden a la DB ni a los workers directamente.
- No hace falta una librería externa: el sistema de señales de Qt ya es thread-safe entre hilos (conexiones *queued*).

### 2.2 Audio
- **`QMediaPlayer` + `QAudioOutput`**: los mp3 se reproducen de forma nativa con el backend FFmpeg de Qt ≥ 6.5, sin dependencias extra.
- `QSoundEffect`: solo para WAV cortos y sin comprimir (sonidos de clic de la UI).
- `pygame.mixer`: **descartado**, porque agrega una segunda pila de audio (SDL) que compite con el event loop de Qt y engorda el empaquetado.
- Un único `AudioService` con `play(path)` / `stop()`. Se llama a `stop()` en cada cambio de vista y cuando vence la inactividad.

### 2.3 Modo kiosco sin permisos de administrador
> **Alcance:** el bloqueo de teclas y el autoarranque descritos aquí son de Windows. En la Jetson (Linux) se mantienen el supervisor y las ventanas a pantalla completa que ignoran el cierre, sin probar aún como kiosco; el bloqueo de teclas y el arranque automático se configuran en Ubuntu y están pendientes (Fase 10).

- Ventana `FramelessWindowHint | WindowStaysOnTopHint` en pantalla completa.
- Hook de teclado de bajo nivel `WH_KEYBOARD_LL` vía `ctypes` (funciona como usuario normal), que bloquea Win, Alt+Tab, Alt+F4 y Ctrl+Esc.
- Autoarranque con la clave `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` (no requiere admin).
- `launcher/supervisor.py`: un proceso padre ligero que relanza la app si termina de forma inesperada (reintentos con backoff y logs).
- Todo se controla con `kiosk.enabled`. En desarrollo está apagado. La única salida en kiosco es "Cerrar el programa" en el panel admin (con contraseña), que termina con código 0 para que el supervisor no la reabra.
- El hook corre en su propio hilo con bucle de mensajes Win32: Windows quita en silencio un hook cuyo hilo tarda más de ~1 s, y el hilo GUI puede estar ocupado.
- Las ventanas del kiosco ignoran el cierre, salvo cuando Windows cierra sesión o se apaga (`commitDataRequest`), para no aparecer como "esta app impide apagar".
- Limitación conocida: Ctrl+Alt+Supr (Secure Attention Sequence) no se puede bloquear desde una app. Es propia de Windows: si se instala en un PC con Windows, se cubre con Assigned Access o Shell Launcher, si TI lo permite.

### 2.4 Persistencia
**SQLite (modo WAL) + SQLAlchemy 2.0 + Alembic** para el contenido editable, y **Pydantic v2** para validación y configuración.
- El CRUD con efecto inmediato, los avistamientos con consultas por fecha y las relaciones especie ↔ traducción ↔ medios encajan mejor en una base relacional que en JSON sueltos.
- Alembic permite evolucionar el esquema sin perder los datos que haya cargado el parque.
- Pydantic valida los formularios admin, la importación de semillas (`seed/*.json`) y `config.toml` (con pydantic-settings).
- Los textos de UI van en `locales/es.json` y `locales/en.json`. El contenido (fichas y quiz) va en tablas de traducción por idioma, editables desde el CRUD.
- Los medios (fotos, mp3, mp4) se guardan como archivos en `data/media/`, y la DB solo guarda la ruta relativa.
- Respaldo (`data/backup.py`, Guía 2.4): una copia diaria de la DB con la API de respaldo de SQLite (segura con la app escribiendo), comprobada con `quick_check` y guardada como un solo archivo en `data/backups/`; se conservan 7. Se hace antes de migrar, para poder deshacer una migración fallida. Como máximo se pierde un día de cambios. Una copia en el mismo disco no sobrevive a un disco dañado, así que `scripts/backup.py export` lleva copias + medios a un pendrive o carpeta de red (procedimiento mensual).

### Esquema (implementado en la Fase 3; migración inicial en `migrations/versions/`)
```
species(id, key UQ, scientific_name, model_class_name UQ NULL, size_cm_min, size_cm_max,
        conservation_status [UICN], photo_path, audio_path, in_catalog, active, sort_order)
species_translation(species_id, lang, common_name, habitat, diet, description)      PK(species_id, lang)
quiz_question(id, key UQ, active, sort_order)
quiz_question_translation(question_id, lang, text, explanation)                    PK(question_id, lang)
quiz_option(id, question_id, is_correct, sort_order)
quiz_option_translation(option_id, lang, text)                                     PK(option_id, lang)
sighting(id, class_name, first_seen, last_seen, max_count, best_conf)              UQ(class_name, first_seen)
admin_user(id, username, password_hash, active, created_at)                       UQ(username)
audit_log(id, at, username, action, target)                                        (quién cambió qué)
app_setting(key, value)                                                            PK(key)
```
- `key` es un identificador estable (slug) que usan las semillas y el admin. Las bajas son lógicas (`active=False`).
- `in_catalog=False` corresponde a la ficha genérica "Ave del humedal", enlazada a la clase `bird` del modelo COCO.
- Fase 7 (migración `c12a29f37600`): `admin_user` guarda solo hashes argon2id y usuarios en minúscula; las cuentas se desactivan, no se borran. Los intentos fallidos se cuentan en memoria (`AuthService`), no en la DB. `app_setting` guarda ajustes de contenido editables desde el admin; hoy solo `contingency_video` (ruta relativa a `data/media/`).

## 3. Stack
| Área | Librería |
|---|---|
| Runtime | Python 3.12, gestionado con **uv** |
| GUI | PySide6 ≥ 6.8 (Widgets + QSS) |
| Video | opencv-python (backend FFmpeg, `rtsp_transport=tcp`) |
| IA | ultralytics. Jetson: PyTorch con CUDA 13.0 para ARM, incluido en su paquete portable. Extra `cpu`: torch CPU + **openvino** (equipos de desarrollo AMD/Intel). Extra `cu128`: torch ≥ 2.7 con CUDA 12.8 (PC con Windows y GPU NVIDIA, alternativa) |
| Tracking | ByteTrack integrado en `model.track(persist=True)` |
| Datos | SQLAlchemy 2.0, Alembic, pydantic, pydantic-settings |
| Seguridad | argon2-cffi |
| Observabilidad | logging (stdlib) + RotatingFileHandler, psutil |
| Dev | pytest, pytest-qt, ruff, mypy, pre-commit |

## 3.1 Hardware de desarrollo vs producción
Solo la inferencia depende de la GPU. PySide6, OpenCV (lectura de video), SQLite y el audio funcionan igual en todos los equipos.

**Equipo definitivo (decidido el 24-11-2026): NVIDIA Jetson Orin Nano Super** (Linux ARM, 8 GB compartidos entre CPU y GPU). Reemplaza el plan inicial de un PC con Windows y RTX 5090, que queda como alternativa soportada.

| Equipo | Instalación | Backend | FPS de la IA |
|---|---|---|---|
| PC dev (Ryzen 5 7600 + GPU AMD gfx1200) | `uv sync --extra cpu` | `openvino` CPU: **30 ms** · `intel:gpu` (GPU AMD, no oficial): **14 ms** · `torch` CPU: 22 ms | **Medido** (yolov8n): la IA procesa los 24 FPS del video |
| Notebook (Intel Iris) | `uv sync --extra cpu` | `openvino`, `device = "intel:gpu"` | ~20–30 (por medir) |
| **Parque: Jetson Orin Nano Super** | Paquete portable para Linux ARM (`instalar.sh`) | `torch` CUDA (TensorRT como mejora) | **Medido** (modelo de especies, 30-11-2026): 23,7 FPS, con el video a 25 FPS |
| Alternativa: PC con Windows y GPU NVIDIA | `uv sync --extra cu128` | `torch` CUDA, `half=True` | Sin medir |
| Cualquiera | — | `fake` (cajas sintéticas) | UI y tests |

- **Extras en conflicto con uv**: `cpu` → índice `pytorch-cpu`; `cu128` → índice `pytorch-cu128`. Se declaran en `[tool.uv.sources]` con `[tool.uv] conflicts`, así un solo `pyproject.toml` y un solo `uv.lock` sirven para todos los equipos.
- **Un solo `UltralyticsDetector`**: `YOLO()` carga tanto `.pt` como `*_openvino_model/`, y `model.track()` + ByteTrack funcionan igual con ambos.
- `scripts/export_model.py` ejecuta `YOLO(weights).export(format="openvino")`.
- `vision.device = "auto"`: elige cuda si está disponible; si no, intel:gpu cuando el backend es OpenVINO y hay iGPU Intel; si no, cpu. El dispositivo elegido se registra en el log.
- **No se usa** ROCm ni torch-directml en Windows, porque son inestables o están poco mantenidos.
- OpenVINO lista la GPU AMD como "GPU" vía OpenCL. Funciona, pero Intel no lo soporta oficialmente, por eso `auto` no la elige y hay que indicarla explícitamente.
- RNF-01 (≥ 15 FPS) se certifica en la Jetson. Las sesiones cortas del 30-11 y el 02-12-2026 superaron la meta; falta la jornada de 8 h con la cámara del parque.

## 4. Hilos y flujo de datos
```
 [VideoWorker live]  ──► LatestFrameSlot(live) ──┐
   RTSP / mock, reconecta con backoff            │      ┌──► VideoView (GUI, QPainter: frame + cajas)
                                                 ├─ FailoverSupervisor ─ fuente activa ─┤
 [VideoWorker contingencia] ► LatestFrameSlot(cont)┘   (QTimer, >3 s sin frames)        └──► InferenceWorker
                                                                                      (frame visible, vivo o contingencia)
 InferenceWorker ── DetectionResult(detections, frame, source) ──► overlay / "En pantalla ahora" (siempre)
                                                                    └──► SightingRegistry ──► DB + lista del día
                                                                         (solo si source = LIVE)
```
- **LatestFrameSlot**: un único hueco protegido por lock, donde el frame nuevo reemplaza al anterior. Así se consigue el *drop-frame* natural y no se acumula retraso.
- **VideoWorker**: usa `cv2.CAP_PROP_BUFFERSIZE=1` y `OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp"` con timeouts. Si falla la lectura, libera la captura y reintenta con backoff exponencial (tope de 10 s). En modo mock, cuando el archivo termina, vuelve al inicio.
- **FailoverSupervisor**: si pasan más de `failover_timeout_s` sin frames en vivo, cambia a contingencia y emite `sourceChanged`. Vuelve a la señal en vivo tras N frames sanos consecutivos (histéresis, para evitar el parpadeo).
- **InferenceWorker**: se carga el modelo según `vision.backend`/`vision.device` y se hace un *warm-up* al arrancar. Usa FP16 (`quantize=16`) solo en CUDA. Analiza el fotograma **visible**: durante la contingencia sigue detectando, para que la experiencia no se interrumpa y los visitantes puedan seguir tocando aves e interactuando. Cada `Frame` y cada `DetectionResult` llevan su `source` (`LIVE`/`CONTINGENCY`), y solo los resultados `LIVE` se suman a los avistamientos del día, porque las aves del video de contingencia no están en el humedal. Mide los FPS de inferencia (objetivo ≥ 15).
- **Overlay**: el video se pinta a los FPS de la cámara y las cajas se actualizan a los FPS de inferencia. Las cajas desaparecen si tienen más de ~0.5 s de antigüedad.

## 5. Persistencia temporal de avistamientos
Un avistamiento es un **episodio de presencia de una especie** (`SightingRegistry`):
1. El tracker recibe detecciones desde `vision.track_conf` (0.25), para que no pierda el ave cuando la confianza baja un momento. Solo se muestran y cuentan las ≥ `vision.conf` (0.70).
2. Empieza un episodio cuando aparece una detección **con `track_id`** de una especie que estuvo ausente al menos `sightings.cooldown_min`. ByteTrack confirma un objeto tras verlo en ≥ 2 fotogramas, lo que filtra falsos positivos de un solo fotograma.
3. Mientras la especie siga viéndose, se actualiza el mismo episodio (`last_seen`, `max_count`, que es el máximo de individuos simultáneos). Un ave inmóvil durante horas, o re-identificada por el tracker tras un movimiento del PTZ, nunca se duplica.
4. La lista "Avistamientos de la jornada" muestra solo la fecha local de hoy y descarta los días anteriores, así la memoria no crece con los días.

## 6. Pantallas
`ui/screen_manager.py` maneja dos paneles únicos, `VideoPanel` (video, recuadros y HUD) y `ConsolePanel`, y los mueve entre dos ventanas sin recrearlos. Así el video, la IA y un quiz en curso nunca se interrumpen.
- **Planificador puro** `plan_screens(screens, touch_screen_name)`:
  - **2 o más pantallas → DUAL:** la consola va en la pantalla de `ui.touch_screen_name` (o en la principal si no se configuró o no está conectada); el video va a pantalla completa y sin bordes en **la más grande de las demás** (muro o proyector).
  - **1 pantalla → SPLIT:** una ventana con 70 % de video y 30 % de consola.
- Windows no informa qué pantalla es táctil, por eso se configura por nombre. Al iniciar, el log lista las pantallas (`Screen N: 'nombre' WxH`).
- **Conmuta en caliente** con `screenAdded`, `screenRemoved` y `primaryScreenChanged`, con un retraso de 500 ms porque Windows emite varios eventos por cambio.
- En pantallas táctiles anchas, la consola es una **columna centrada de 960 px** (`tokens.CONSOLE_MAX_WIDTH_PX`).
- Cerrar cualquiera de las dos ventanas cierra la app. En modo kiosco (Fase 8) no se pueden cerrar.
- **Tocar un ave detectada:**
  - En modo dividido, tocar un recuadro del video abre su ficha. El área táctil de cada recuadro se agranda hasta 44 px y, si hay recuadros superpuestos, gana el más pequeño.
  - En modo dual el muro no es táctil; la consola ofrece "En pantalla ahora".

## 7. Inactividad y recarga en caliente
- Un event filter global en `QApplication` (eventos de toque, mouse o tecla) reinicia un `QTimer` de `ui.inactivity_s`. Al vencer: vuelve al inicio, detiene el audio y cierra la sesión admin.
- Los repositorios emiten `contentChanged(entity: str)` y las vistas afectadas se recargan, sin reiniciar ni recompilar.

## 8. Estructura de directorios
```
proyecto_obserbatorio/
├─ CLAUDE.md · PROJECT_SPECIFICATION.md · pyproject.toml · uv.lock · config.example.toml · config.prod.example.toml
├─ docs/           ARQUITECTURA.md · PLAN_IMPLEMENTACION.md
├─ src/observatorio/
│  ├─ __main__.py  app.py  config.py  logging_setup.py
│  ├─ core/        state.py (AppState) · inactivity.py · now_on_screen.py · quiz_game.py · metrics.py · admin_session.py · health.py (línea Health: del log)
│  ├─ video/       frame_slot.py · video_worker.py · failover.py · sources.py · pipeline.py
│  ├─ vision/      detector.py (Protocol) · device.py · ultralytics_detector.py · fake_detector.py · inference_worker.py · sightings.py · pipeline.py
│  ├─ data/        db.py · models.py · repositories.py · schemas.py (Pydantic) · seed.py
│  ├─ services/    audio.py · i18n.py · media_store.py · auth.py (argon2 + bloqueo) · contingency.py (video de contingencia elegido)
│  ├─ ui/          screen_manager.py (modo dual/dividido, planificador, ventanas) · video_panel.py (video + recuadros + HUD)
│  │  ├─ console/  console_panel.py (+ candado admin) · views.py (inicio, guía, ficha, avistamientos) · quiz_view.py · common.py
│  │  ├─ admin/    admin_area.py (páginas + teclado) · page.py (AdminPage, Form) · context.py · account_pages.py (primer uso, login, inicio, cuentas) · species_pages.py · quiz_pages.py · contingency_page.py
│  │  ├─ widgets/  video_view.py · touch_button.py · content_button.py · virtual_keyboard.py
│  │  └─ theme/    tokens.py (marca Colbún, tamaños, contraste) · stylesheet.py (QSS generado) · fonts.py (Montserrat)
│  ├─ kiosk/       keyboard_hook.py (WH_KEYBOARD_LL) · autostart.py (HKCU Run)
│  └─ launcher/    supervisor.py (`python -m observatorio.launcher`)
├─ locales/        es.json · en.json
├─ assets/         contingency.mp4 · test_video.mp4 · brand/ (logo Colbún) · fonts/ (Montserrat + OFL) · quibar/ (mascota recortada + original) · ui/ (silueta SVG)
├─ data/           observatorio.db · media/{photos,audio,video}/   (git-ignored)
├─ seed/           species.json · quiz.json
├─ models/         weights/*.pt   (git-ignored)
├─ training/       build_dataset.py · merge_dataset.py · audit_labels.py · review/ · kit/
├─ migrations/     (Alembic)
├─ scripts/        create_admin.py · export_model.py · autostart.py · soak_test.py
└─ tests/          unit/ · qt/ · fixtures/
```

## 9. Riesgos y mitigaciones
| Riesgo | Mitigación |
|---|---|
| Licencia AGPL de Ultralytics | Protocol `Detector` aislado; se revisa antes del despliegue. Alternativas permisivas: RF-DETR, RT-DETR, YOLOX. |
| Diferencias entre dev (Windows, AMD/Intel) y prod (Jetson, Linux ARM) | Backend configurable, lo exclusivo de Windows protegido por `sys.platform`, tests sin GPU y pruebas en la Jetson desde el 26-11-2026. |
| `VideoCapture.open()` bloqueante en RTSP | Siempre dentro del worker, con timeouts de FFmpeg. La GUI nunca espera. |
| Fugas de memoria en 8 h | Copias explícitas de `QImage`, sin colas de frames, `scripts/soak_test.py` con psutil y logs de RSS cada minuto. |
| Aves que no están en la guía | El modelo las reconoce como "otra ave" y abren la ficha genérica "Ave del humedal". El mapeo `model_class_name → species` está en la DB. |
| Mala lectura de pantallas táctiles en Windows | `ui.touch_screen_name` configurable y la calibración "Tablet PC Settings" documentada para TI. |
