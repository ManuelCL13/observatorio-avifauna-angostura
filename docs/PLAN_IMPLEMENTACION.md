# Plan de implementación por fases

Cada fase termina en algo **demostrable** y con tests verdes (`uv run pytest`, `ruff`, `mypy`). El orden prioriza mostrar avances temprano: la demo de video + IA llega en la Fase 2.

Trazabilidad de requisitos: RF-01 → F8 · RF-02 → F1 · RF-11 → F1 · RF-04/05 → F2 · RF-06/07 → F4 · RF-08 → F4 · RF-09 → F5 · RF-12/13/14 → F7 · RNF-01 → F2 · RNF-02/04 → F4 · RNF-03 → F8 · RNF-07 → F3 · Dual/split → F6.

---

## Fase 0 — Andamiaje
**Tareas**
- `git init`, `.gitignore` (`data/`, `models/weights/`, `.venv/`, `config.toml`, `logs/`).
- `pyproject.toml` con uv: dependencias del stack y extras en conflicto `cpu` (torch CPU + openvino, índice `pytorch-cpu`) y `cu128` (índice `pytorch-cu128`), declarados en `[tool.uv.sources]` y `[tool.uv] conflicts`. Configuración de ruff, mypy y pytest. `pre-commit`.
- `config.py` (pydantic-settings, lee `config.toml`), con `config.example.toml` (dev) y `config.prod.example.toml` (parque) que incluyen todos los flags.
- Commits en español con Conventional Commits (ver `CLAUDE.md`).
- `logging_setup.py` (consola + archivo rotativo en `logs/`).
- `app.py` / `__main__.py`: crea `QApplication` y muestra una ventana vacía.

**Criterios de aceptación**
- `uv sync --extra cpu` + `uv run python -m observatorio` abren la ventana en el PC AMD y en el notebook Intel.
- `uv lock` resuelve ambos extras (`cpu` y `cu128`) sin conflicto.
- `uv run pytest` pasa (test de humo de la config).

## Fase 1 — Video y failover (RF-02, RF-11)
**Tareas**
- `LatestFrameSlot` (thread-safe, un solo hueco).
- `VideoWorker(QThread)` para `mock` (bucle sobre `assets/test_video.mp4`) y `rtsp` (TCP, buffer 1, reconexión con backoff).
- `FailoverSupervisor` (umbral de 3 s, histéresis al volver) y worker de contingencia sobre `assets/contingency.mp4`.
- `VideoView` (QPainter, mantiene la relación de aspecto) y HUD de FPS en modo debug.
- Placeholders generados de `test_video.mp4` y `contingency.mp4` si no existen los reales.

**Criterios de aceptación**
- Al simular el corte (F9 en modo debug o una URL RTSP inválida), la contingencia aparece al superar los 3 s sin frames (medido: 3,16 s). Guía 2.5: como la meta del RNF-03 es ≤ 3 s, `failover_timeout_s` bajó a 2,5 s (medido: 2,52-2,60 s). Al restaurar, vuelve a la señal en vivo tras `recovery_s` de señal estable, sin parpadeo (medido: 2,16 s).
- ✅ Completada. Memoria estable en 12 ciclos de corte y recuperación (~347 MB con dos decodificadores 1080p).
- La GUI sigue respondiendo durante la reconexión.

**Tests:** `LatestFrameSlot` (concurrencia), `FailoverSupervisor` con reloj y `FakeCapture` inyectados.

## Fase 2 — Detección IA ⭐ (RF-04, RF-05, RNF-01) — *demo de avances*
**Tareas**
- Protocol `Detector` y dataclass `Detection(bbox, label, conf, track_id, class_name)`.
- `UltralyticsDetector`: pesos COCO (`.pt` u OpenVINO), filtro de la clase `bird`, `track(persist=True, tracker="bytetrack.yaml")`, `half` solo en CUDA y *warm-up*.
- Selección de dispositivo (`vision.device = auto`: cuda → intel:gpu → cpu), registrada en el log.
- `scripts/export_model.py` (export a OpenVINO para los equipos de desarrollo).
- `FakeDetector` (cajas sintéticas, para PCs sin GPU y para tests).
- `InferenceWorker` con drop-frame sobre el fotograma visible. En contingencia sigue detectando para mantener la interacción, pero no suma avistamientos.
- Overlay: cajas y etiquetas solo si conf ≥ 0.70. Varias aves a la vez.
- `SightingRegistry` (track_id nuevo + cooldown por especie), por ahora en memoria.

**Criterios de aceptación**
- La detección corre en el PC AMD (OpenVINO CPU) y en el notebook Intel (OpenVINO iGPU), con los FPS de cada equipo registrados en el log.
- ≥ 15 FPS de inferencia en NVIDIA: prueba temprana si hay acceso a un equipo; si no, se valida en la Fase 10.
- Un ave quieta mantiene su caja y genera un solo avistamiento.
- ✅ Completada en el PC AMD (app completa + `test_video.mp4`): IA a 23,9 FPS (procesa todos los fotogramas) con 30 ms en CPU y 14 ms en GPU AMD vía OpenVINO; video estable a 24 FPS; un episodio de avistamiento con máximo 3 aves simultáneas. ⏳ Pendiente: medir en el notebook Intel.

**Tests:** `SightingRegistry` (duplicados, cooldown, reasignación de IDs), `InferenceWorker` con `FakeDetector`.

## Fase 3 — Capa de datos (RNF-07)
**Tareas**
- `db.py` (engine SQLite WAL, sesión), `models.py` según el esquema de `ARQUITECTURA.md` y migración inicial con Alembic.
- `schemas.py` (Pydantic) y `repositories.py` (`SpeciesRepo`, `QuizRepo`, `SightingRepo`, `SettingsRepo`) con la señal `contentChanged`.
- `MediaStore` (copiar, validar extensión/tamaño, rutas relativas).
- `seed/species.json` (Tagua, Pato jergón, Pato maicero, Garza + "Ave" genérica) y `seed/quiz.json` en ES/EN. Comando de seed.
- El `SightingRegistry` pasa a persistir en `SightingRepo`.

**Criterios de aceptación:** DB creada desde cero con `alembic upgrade head` + seed. Tests de repositorios sobre SQLite temporal.
- ✅ Completada. La app migra y siembra sola al iniciar (6 fichas, 8 preguntas). Los avistamientos se guardan y se restauran tras un reinicio sin duplicarse (verificado con la app real). Los recuadros toman el nombre de la ficha y se actualizan al editarla. 127 tests. ⏳ Contenido de las semillas pendiente de validación por el parque.

## Fase 4 — Consola táctil (RF-06, RF-07, RF-08, RNF-02, RNF-04)
**Tareas**
- `AppState`, navegación con `QStackedWidget`, `I18nService` (+ `locales/*.json`) y selector ES/EN.
- Tema: `tokens.py` + QSS generado (`stylesheet.py`), fuente Segoe UI (incluida en Windows, sin archivos que distribuir), `TouchButton` ≥ 44 px.
- Vistas: Inicio, Catálogo, Ficha (foto, nombres, hábitat, alimentación, tamaño, estado de conservación, botón de canto), Avistamientos del día, "En pantalla ahora".
- `AudioService` (QMediaPlayer) con stop al cambiar de vista.
- `InactivityWatcher` de 60 s.

**Criterios de aceptación**
- Recorrido completo del visitante en ambos idiomas.
- Verificación de contraste (script o checklist) y de objetivos ≥ 44 px.
- La respuesta a un toque se percibe instantánea (sin trabajo pesado en los handlers).

**Tests (pytest-qt):** cambio de idioma, inactividad, stop de audio al navegar.
- ✅ Completada. Modo un monitor 70/30 (video + consola). Contraste verificado por test (todos los pares ≥ 4,5:1), todos los botones ≥ 44 px (los principales de 64 px), navegación medida < 300 ms por test, audio real probado. 179 tests. ⏳ Pendiente: fotos y cantos reales; probar en la pantalla táctil física.

## Fase 4b — Identidad visual Colbún ✅
Retroalimentación del docente: usar colores y tipografía de Colbún (manual de marca 2023).
- Montserrat (OFL) incluida en `assets/fonts/`, con la jerarquía del manual. Logo sin slogan en el encabezado, respetando el tamaño mínimo y el espacio de seguridad. Franja decorativa degradada.
- Los colores brillantes de marca no alcanzan 4,5:1 con texto blanco, así que van como acentos. Botones y estados activos usan el azul oscuro de marca `#3662B2` (5,9:1). Contraste verificado por test.

## Fase 5 — Quiz de Quíbar (RF-09) + Guía tipo Pokédex
**Tareas:** vista de quiz con ilustración de Quíbar, N preguntas aleatorias activas, feedback inmediato por respuesta, puntaje final con mensaje educativo y opción de reintentar.
**Criterios de aceptación:** partida completa en ES/EN; el quiz respeta preguntas activas/inactivas.

### Guía tipo Pokédex (sugerencia del docente)
Decisión del usuario: la Pokédex es **solo el estilo visual**. Todas las aves se ven siempre completas, sin bloqueos ni siluetas por "descubrir", y sin etiquetas de "tipo".
- La pestaña "Aves" es una **guía en cuadrícula** de 2 columnas, con entradas numeradas (N.º 001…) según el orden del catálogo, foto (o silueta genérica si aún no hay) y nombre común y científico.
- La ficha de cada especie muestra su número de entrada.
- En la interfaz no se usa la palabra "Pokédex" (marca registrada de Nintendo): se llama "Guía de aves".

✅ **Completada (Fase 5).**
- **Quiz de Quíbar** (4.ª pestaña):
  - Inicio con la mascota oficial; el render 3D se recortó del fondo conservando el blanco de los ojos.
  - Preguntas al azar (`quiz.questions_per_game`, 5 por defecto) con alternativas mezcladas.
  - Retroalimentación inmediata: verde/rojo con íconos ✔/✘ dibujados (no solo color), la respuesta correcta y la explicación.
  - Puntaje final con mensaje según el resultado.
- **Comportamiento de la partida:**
  - Cambiar de idioma a mitad de partida conserva la pregunta, el orden de las alternativas y las respuestas.
  - La partida en curso se mantiene al cambiar de pestaña; la inactividad la reinicia.
- `ContentButton`: botones con texto que salta de línea, para alternativas largas en pantallas angostas.
- 205 tests.

## Fase 6 — Gestión de pantallas
**Tareas:** `ScreenManager`, `WallWindow`, `ConsoleWindow`, `SplitWindow` 70/30, conmutación en caliente, hit-test sobre las cajas en modo dividido.
**Criterios de aceptación:** funciona con 1 y 2 monitores; al desconectar uno, pasa a modo dividido sin reiniciar.
- ✅ Completada.
  - Probada en el PC de desarrollo con 2 monitores reales: consola maximizada en el ASUS 2560×1440 (principal, columna centrada de 960 px) y video a pantalla completa en el monitor 1920×1080.
  - El planificador está probado con 1, 2 y 3 pantallas, nombre táctil configurado o ausente y monitores con el mismo nombre.
  - Los cambios dividido ↔ dual conservan los mismos paneles.
  - Tocar un recuadro abre la ficha.
  - 222 tests.
  - ⏳ Probar a mano desconectar y reconectar un monitor con la app abierta.

### Fase 6b — Panel lateral en pantallas anchas ✅
Sugerencia del usuario: la consola se veía vacía en la pantalla táctil ancha.
- Panel lateral permanente a la derecha, con "En pantalla ahora" (tocable) y "Avistamientos de hoy" (se actualiza solo). Sigue visible mientras se usa la guía o el quiz.
- Solo cuando la consola tiene al menos 1000 px de ancho; en consolas angostas sigue la pestaña "Hoy".
- La guía pasa a 3 columnas cuando hay espacio. Inicio agrega el acceso "Jugar el Quiz de Quíbar".
- Probado en los 2 monitores reales: consola de 1440 px con el panel lateral. 229 tests.

## Fase 7 — Administración (RF-12, RF-13, RF-14) ✅
**Tareas**
- Icono de candado → login; `AuthService` (argon2, bloqueo tras 5 intentos durante 5 min); `scripts/create_admin.py`.
- `VirtualKeyboard` (ES con ñ y tildes, teclas ≥ 44 px), que se muestra al enfocar un campo.
- CRUD de especies (alta, edición, baja lógica, foto y mp3 vía `MediaStore`), editor del quiz y selector + preview del video de contingencia.
- Recarga en caliente mediante `contentChanged`. La sesión admin se cierra por inactividad.

**Criterios de aceptación:** editar una ficha o pregunta se ve al instante en la consola; cambiar el video de contingencia aplica sin reiniciar.

**Decisiones del usuario (2026-10-13), antes de implementar:**
- **Varias cuentas** de administrador, cada una con su usuario y contraseña (argon2); se registra quién hizo cada cambio.
- **Primer admin por pantalla de primer uso:** si no existe ninguno, el candado ofrece crearlo con el teclado en pantalla (`scripts/create_admin.py` queda como alternativa para TI).
- **Bloqueo:** 5 intentos fallidos → 5 minutos sin poder ingresar.
- **Solo contenido:** fichas, fotos, cantos, quiz y video de contingencia. La configuración técnica (cámara, pantallas) sigue en `config.toml`.

**Resultado**
- ✅ Completada. Candado en el encabezado → primer uso o login. Inicio del panel con los últimos cambios (quién y qué). Fichas: alta, edición, baja/reactivación con doble toque, foto y canto. Quiz: textos, 2 a 4 alternativas y la correcta. Video de contingencia: vista previa; el video nuevo se valida y copia en segundo plano y se aplica sin reiniciar. Cuentas: crear, desactivar otras y cambiar la propia contraseña.
- Teclado en pantalla propio (ñ, tildes, ¿¡, página de símbolos), teclas de 56 px. En modo de una pantalla el panel usa toda la ventana.
- Los cambios se ven al instante en la consola (verificado por test). La inactividad cierra la sesión. 278 tests. ⏳ Pendiente: probar con la pantalla táctil física y con un pendrive real.

## Fase 8 — Kiosco y operación (RF-01, RNF-03) ✅
**Tareas:** flags de ventana en pantalla completa, `keyboard_hook.py` (`WH_KEYBOARD_LL`), `autostart.py` (HKCU Run), `launcher/supervisor.py` y `scripts/soak_test.py` (registro de RSS, FPS y número de hilos).
**Criterios de aceptación**
- Con `kiosk.enabled=true` no se puede salir con Alt+Tab, Alt+F4, Win ni Ctrl+Esc.
- La app arranca sola al iniciar sesión y se relanza si se mata el proceso.
- 8 h continuas con RSS estable (crecimiento < 5 %).

**Resultado**
- ✅ Supervisor (`python -m observatorio.launcher`): reabre la app en 2 s si se cierra sola o se mata desde el Administrador de tareas (espera que se duplica en cierres seguidos, tope 60 s); una salida con código 0 lo detiene. Probado matando cada uno de los dos procesos `python.exe` de la app. Una sola copia del supervisor y de la app a la vez.
- ✅ Arranque automático: `scripts/autostart.py install | uninstall | status | start` (HKCU Run + `pythonw`, sin consola ni permisos de admin). ⏳ Pendiente: que el usuario lo pruebe cerrando y abriendo sesión.
- ✅ Con `kiosk.enabled = true`: ventanas a pantalla completa, siempre encima, que ignoran Alt+F4 y la X; hook de teclado en su propio hilo (Win, Alt+Tab/Esc/F4/Espacio, Ctrl+Esc y Ctrl+Mayús+Esc). Probado: la tecla Windows simulada queda bloqueada y la app sigue abierta tras Alt+F4.
- ✅ Única salida: "Cerrar el programa" en Ajustes del panel admin (doble toque, queda en la bitácora). Al cerrar sesión o apagar Windows, las ventanas sí se dejan cerrar.
- ✅ Línea `Health:` en el log cada minuto (memoria, hilos, FPS de video e IA, fuente) y `scripts/soak_test.py` (lanza la app, la cierra al terminar, deja un CSV y juzga: memoria +5 % como máximo, comparando medianas tras 10 min de calentamiento). ⏳ Pendiente: la corrida de 8 h en la Jetson con el modelo de especies (Fase 10).

## Fase 9 — Modelo de especies locales
**Especies (lista entregada para el aprendizaje):** cisne de cuello negro, gaviota de Franklin, huala, pato cuchara, pato jergón chico, pato rana de pico delgado, tagua común y yeco (8 clases).

**Regla:** el modelo se entrena con imágenes y videos propios de la Fase 9, **nunca** con `assets/test_video.mp4` ni `assets/contingency.mp4` (armados con `scripts/build_videos.py`), que sirven para mostrar el sistema funcionando con aves que el modelo no vio.

**Tareas**
- `training/README.md` con la guía de captura en el humedal y de etiquetado en Label Studio o CVAT, exportado a formato YOLO.
- `dataset.yaml`, `train.py` (fine-tuning desde yolov8n/yolo11n), `evaluate.py` (mAP y matriz de confusión).
- Cambio de pesos vía `vision.weights` y mapeo `model_class_name → species` en la DB.

**Criterios de aceptación:** el modelo entrenado reconoce las 8 especies con mAP50 aceptable (umbral a definir con datos reales).

**Resultado (28-11-2026)**
- ✅ `modelo_aves9_yolo11s.pt`: YOLO11s 640, 9 clases (las 8 aves + `bird` = "otra ave", que abre la ficha genérica), 5092 fotos (iNaturalist nuestras + dataset de Seba, revisadas en Label Studio, unidas con `training/merge_dataset.py`), 6 h en una GTX 1650 Super.
- Fotos de prueba: mAP50 0,903 (tagua 0,977 · cuchara 0,966 · gaviota 0,959 · huala 0,951 · rana 0,946 · jergón 0,904 · yeco 0,871 · cisne 0,868 · otra ave 0,684).
- Videos de demostración (`scripts/eval_video.py`, conf 0,70): acierto medio 89 % (demo) y 79 % (contingencia) sobre las 8 aves; el modelo anterior de 4 aves inventaba especies en 15 de 15 tramos de aves que no conocía. Confusiones restantes: hembras de cuchara ↔ jergón, aves a contraluz → tagua.
- En la Jetson (30-11-2026): IA 23,7 FPS dentro del programa (meta 15).
- ✅ Jergón: chico y grande en una sola clase (docente, 03-12-2026). ⏳ Pendiente: sumar material de la cámara del parque cuando haya acceso.

## Fase 10 — Despliegue y endurecimiento *(posterior)*
Equipo definitivo desde el 24-11-2026: **NVIDIA Jetson Orin Nano Super** (Linux ARM). Reemplaza el plan inicial de un PC con Windows y GPU NVIDIA, que sigue soportado como alternativa (`uv sync --extra cu128`).

**Hecho**
- ✅ Paquete portable para la Jetson (`instalar.sh`, sin internet), probado en el equipo el 26-11-2026.
- ✅ RNF-01 (≥ 15 FPS) en sesiones cortas: 23,7 FPS el 30-11-2026; el 02-12-2026, 24,8 FPS con el video de prueba y 23 a 25 FPS con un teléfono como cámara RTSP. Ese día el equipo arrancó una vez sin la GPU (1,1 FPS) y se resolvió apagándolo y desconectando la energía.

**Pendiente**
- ⏳ Prueba de 8 h en la Jetson (`scripts/soak_test.py`) y corte de cable, con la cámara del parque.
- ⏳ Modo kiosco en Linux: bloqueo de teclas, arranque automático y ahorro de pantalla (Ubuntu/GNOME).
- ⏳ Probar en la Jetson la lectura en voz alta: el paquete la incluye desde el 07-12-2026, pero aún no se prueba en ese equipo.
- ⏳ Instalación en la sala y aceptación con Colbún (CP-21): fecha por confirmar.
- Revisión de la licencia de Ultralytics con Colbún (Enterprise, publicación AGPL o detector alternativo).
- Checklist de puesta en marcha: URL RTSP, mapeo de la pantalla táctil, volumen y prueba de failover in situ.
