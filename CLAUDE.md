# Observatorio Inteligente de Avifauna — Parque Angostura (Colbún)

Kiosco educativo 100 % local (Windows + GPU NVIDIA): video RTSP de cámara Dahua → detección de aves con YOLO → consola táctil con fichas, cantos, quiz de Quíbar y panel admin. Especificación completa: `PROJECT_SPECIFICATION.md`. Arquitectura y decisiones: `docs/ARQUITECTURA.md`. Fases: `docs/PLAN_IMPLEMENTACION.md`.

## Comandos
- Instalar (dev, PC AMD / notebook Intel): `uv sync --extra cpu` · Instalar (parque, NVIDIA): `uv sync --extra cu128`
- Exportar modelo a OpenVINO (equipos dev): `uv run python scripts/export_model.py`
- Ejecutar (dev, cámara simulada): `uv run python -m observatorio`  (usa `config.toml`; `video.source = "mock"`)
- Tests: `uv run pytest` · Solo Qt: `uv run pytest tests/qt`
- Lint/format/tipos: `uv run ruff check . --fix; uv run ruff format .; uv run mypy src`
- Migraciones: `uv run alembic revision --autogenerate -m "msg"` (la app aplica `upgrade head` sola al iniciar; el test `test_migrations_match_the_models` falla si un modelo cambió sin migración)
- Semillas (`seed/*.json`): se cargan solas solo en tablas vacías; reimportar a propósito: `uv run python -m observatorio.data.seed --force`
- Crear admin: `uv run python scripts/create_admin.py`
- Arranque automático (usuario actual, HKCU Run → supervisor): `uv run python scripts/autostart.py install | uninstall | status | start`. Supervisor a mano: `uv run python -m observatorio.launcher` (reabre la app si termina con código ≠ 0; con 0 se detiene)
- Prueba larga: `uv run python scripts/soak_test.py --hours 8` (`--hours 0.2 --fake --interval 5 --warmup 1` = corta; `--analyze` juzga el log existente). Lee las líneas `Health:` que la app escribe cada `logging.health_interval_s`
- Respaldos de la base: la app copia `data/observatorio.db` una vez al día (al iniciar, antes de migrar, y revisa cada hora) a `data/backups/<nombre>-AAAA-MM-DD.db` y guarda las últimas `data.backup_keep`. A mano: `uv run python scripts/backup.py list | now | export <carpeta o pendrive> | restore <fecha o ruta>` (`restore` exige el programa cerrado y guarda antes la base actual como `antes-de-restaurar-*.db`; `export` lleva copias + `data/media`, nunca `config.toml`). Un respaldo fallido solo se registra: nunca detiene el kiosco
- Shell: PowerShell (Windows). No usar `&&`; encadenar con `;`.
- Repositorio: GitHub **privado** `ManuelCL13/observatorio-avifauna-angostura` (remote `origin`, rama `main`). Hacer `git push` al cerrar cada fase. Nunca versionar `config.toml`, `data/`, modelos ni videos (ya están en `.gitignore`).

## Reglas de concurrencia (no negociables)
- El hilo GUI NUNCA hace I/O de red, decodificación de video ni inferencia.
- Workers = subclases de `QThread`; comunicación solo vía `Signal`/`Slot` o `LatestFrameSlot`. Nunca tocar widgets desde un worker.
- Drop-frame: los consumidores leen siempre el frame más reciente; prohibido encolar frames.
- Todo `cv2.VideoCapture` y modelo se libera en `stop()`; cada worker implementa `stop()` + `wait()` y se detiene en `aboutToQuit`.
- Frames hacia la GUI: `QImage` con `.copy()` (no compartir buffers numpy entre hilos).
- Un error inesperado nunca termina un worker: `VideoWorker` lo registra y reconecta con espera creciente; `InferenceWorker` salta ese frame (si el modelo no carga, el video sigue sin IA). Si se cae el proceso entero, el supervisor lo reabre.

## Hardware: desarrollo ≠ producción
- Desarrollo: PC con GPU AMD y notebook con Intel Iris (sin CUDA). Producción (parque): NVIDIA RTX 5090.
- No asumir CUDA. Todo código de inferencia debe funcionar con `vision.backend` = `torch` | `openvino` | `fake`.
- OpenCV lee el video en todos los equipos; solo cambia el motor que ejecuta YOLO (CUDA en el parque, OpenVINO en dev).
- No usar ROCm ni torch-directml. Los tests nunca requieren GPU.

## Convenciones
- Código e identificadores en inglés; textos de UI SOLO vía `i18n.t("clave")` con claves en `locales/es.json` y `locales/en.json` (añadir siempre en ambos).
- Commits en español, formato Conventional Commits: tipo en inglés + descripción en español, imperativo y minúscula. Ej.: `feat(video): agrega supervisor de failover`, `fix(ui): corrige tamaño mínimo de botones`.
- Contenido (especies, quiz) vive en SQLite con tablas de traducción; nunca hardcodear textos de fichas. Idiomas: `config.SUPPORTED_LANGUAGES`; los esquemas Pydantic (`data/schemas.py`) exigen todos.
- Repositorios (`data/repositories.py`) devuelven modelos de lectura ya traducidos (`SpeciesCard`, `QuizItem`); si falta un idioma, caen al español. Bajas = `active=False` (baja lógica), nunca borrar filas.
- Una detección se enlaza a su ficha por `species.model_class_name`: `"bird"` (modelo COCO) → ficha genérica "Ave del humedal"; el modelo de especies de la Fase 9 usa como clases las claves de las 8 aves de la guía (`model_class_name` = `key`, lo verifica `test_schemas.py`). Si ninguna clase de `vision.classes` existe en el modelo, el detector usa todas (cambiar de modelo nunca deja el video sin detecciones). `vision/` no importa `data/`: la persistencia de avistamientos entra por el Protocol `SightingStore`.
- Configuración solo vía `config.py` (pydantic-settings). Nada de constantes mágicas para rutas, umbrales o URLs.
- Rutas de medios relativas a `data/media/`; usar `MediaStore`.
- Fotos y cantos de las semillas en `seed/media/` (versionados). Fotos: Wikimedia Commons con licencia libre. Cantos: iNaturalist CC BY/CC0 o, si no hay (decisión del usuario, uso académico), xeno-canto **CC BY-NC-SA** (nunca "ND": hay que recortarlos); antes de un uso comercial por Colbún reemplazarlos o pedir permiso. Se copian a `data/media/` al sembrar (`MediaStore.install`, nunca sobrescribe). Cada uno lleva crédito en `species.photo_credit`/`audio_credit` ("Autor (fuente) · licencia", se muestra en la ficha) y una fila en `seed/media/CREDITS.md` (lo verifica `test_seed.py`). Equipos con DB existente: `uv run python -m observatorio.data.seed --force`.
- Las vistas no consultan la DB directamente: usan repositorios/servicios y escuchan `contentChanged`.
- El detector se usa a través del Protocol `vision/detector.py`; en `src/` no importar `ultralytics` fuera de `ultralytics_detector.py` (`scripts/` y `training/` sí pueden).
- Ultralytics corre con `YOLO_AUTOINSTALL=false` (kiosco offline): toda dependencia que pida (p. ej. `lap` para ByteTrack) debe declararse en `pyproject.toml`. Precisión FP16 = `quantize=16` (`half` está obsoleto en 8.4).
- Type hints obligatorios; `mypy` y `ruff` limpios antes de cerrar una tarea.

## UI y accesibilidad (WCAG 2.1 AA)
- Objetivos táctiles ≥ 44×44 px (usar `TouchButton`; tamaños en `ui/theme/tokens.py`). `TouchButton` mide su ancho mínimo con su propio texto: **no fijar `min-width` en QSS ni `setMinimumWidth`** (un mínimo explícito hace que Qt ignore ese cálculo y corte el texto en pantallas chicas).
- La ventana abre maximizada (`showMaximized`) y debe caber en 1280×720 lógicos (notebooks con escala de Windows); lo verifica `test_ui_fits_and_never_clips_text_on_small_screens`.
- Pantallas: `ui/screen_manager.ScreenManager` mueve **los mismos** `VideoPanel` y `ConsolePanel` entre ventanas (nunca recrearlos). Hay 1 pantalla → dividido 70/30; 2 o más → consola en `ui.touch_screen_name` (o la principal) y video a pantalla completa en la más grande de las demás. Al reubicar: sacar **ambos** paneles antes de `setCentralWidget` (que borra el contenedor anterior) y luego `show()` (Qt oculta los widgets al cambiarles el padre). La lógica de decisión está en `plan_screens` (pura, testeable).
- **Identidad visual = marca Colbún** (manual 2023 en `docs/marca/`, fuera de git; secciones citadas en `tokens.py`): tipografía **Montserrat** (OFL, en `assets/fonts/`, cargada por `ui/theme/fonts.load_brand_fonts()` antes del stylesheet; jerarquía: títulos Extra Bold, bajadas Medium, texto Regular, botones Bold), logo sin slogan en `assets/brand/` (mín. 56 px de ancho, espacio de seguridad = alto de la "o"), franja decorativa degradada. Los colores brillantes de marca (celeste, verde, naranja, amarillo) **no alcanzan 4,5:1 con texto blanco**: solo como acentos (franja, tintes), nunca detrás de texto; botones y estados activos = azul oscuro de marca `#3662B2`.
- Contraste ≥ 4.5:1; colores solo desde `tokens.py`. Todo par texto/fondo nuevo va en `tokens.TEXT_PAIRS` y todo indicador de estado en `NON_TEXT_PAIRS` (≥ 3:1) (lo verifica `tests/unit/test_theme.py`).
- QSS generado en `ui/theme/stylesheet.py`: **toda regla debe ir con prefijo `#console`** (en Qt un selector de ID le gana a cualquier selector de atributo; sin prefijo, el texto de los botones sale oscuro sobre fondo oscuro). Estilos por propiedades dinámicas: `role` en QLabel, `variant` en botones.
- Consola (`ui/console/`): `ConsolePanel` (encabezado con idioma + vistas + barra inferior) y vistas que se reconstruyen en `refresh()`. Al limpiar, usar `common.clear_layout` (oculta al instante y limpia diseños anidados; `deleteLater` solo deja contenido viejo superpuesto). Servicios entran por `ConsoleContext`.
- Idioma: `core/state.AppState.set_language` → `language_changed` (vistas y etiquetas del video se re-traducen). La inactividad restaura el idioma por defecto.
- Fotos de aves en la guía y la ficha: `common.BirdPhoto` (todo el ancho, marco `tokens.PHOTO_ASPECT` recortado al centro, alto máx. `PHOTO_MAX_HEIGHT_PX` / `ENTRY_PHOTO_MAX_HEIGHT_PX`). `bird_picture` (alto fijo) queda para miniaturas del admin.
- Textos largos dentro de botones: usar `widgets/content_button.ContentButton` (etiquetas que saltan de línea + altura según ancho); `TouchButton` nunca salta de línea y ensancharía la consola.
- Íconos simples (✔/✘, silueta de ave): dibujarlos (`common.answer_mark`, SVG teñido), no usar glifos Unicode: Windows cambia ✔ por un emoji de color.
- Guía de aves = estilo "Pokédex" (decisión del usuario): cuadrícula numerada, **todas las aves siempre visibles**, sin "tipos". No usar la palabra "Pokédex" en la UI (marca registrada).
- Quiz (`ui/console/quiz_view.py` + `core/quiz_game.py`): la partida guarda claves y el orden de las alternativas; los textos se piden en el idioma actual en cada render (cambiar de idioma no reinicia). `QuizRepository.items(keys, lang)` no mezcla; mezcla la partida.
- **Panel lateral** (decisión del usuario, `views.SidePanel`, a la derecha): en consolas de ancho ≥ `tokens.SIDEBAR_BREAKPOINT_PX` (pantalla táctil ancha en modo dual) muestra siempre "En pantalla ahora" + "Avistamientos de hoy". Con el panel visible, la pestaña "Hoy" y esas secciones de Inicio se ocultan. En consolas angostas (modo dividido, notebook) se usa la pestaña "Hoy". La guía usa 3 columnas desde `GUIDE_WIDE_MIN_PX` y se reacomoda sola al cambiar de ancho. Al navegar: `setCurrentWidget` antes de `refresh()` (para que la vista conozca su ancho real).
- "En pantalla ahora": `core/now_on_screen.NowOnScreen` (mantiene la especie `ui.now_on_screen_hold_s` tras salir del cuadro; solo avisa si cambia el conjunto).
- Respuesta táctil ≤ 300 ms: nada pesado en handlers de clic.
- Al cambiar de vista: `AudioService.stop()`.
- Inactividad 60 s → inicio, detener audio, cerrar sesión admin.
- **Panel admin** (`ui/admin/`, Fase 7): candado discreto en el encabezado (solo si se pasa `ConsolePanel(ctx, admin_ctx)`) → `AdminArea` reemplaza la consola de visitantes. Sin admins → `SetupPage` (primer uso); si no → `LoginPage`. Páginas = `AdminPage` (`refresh()` reconstruye; `Form` guarda y restaura lo escrito al cambiar de idioma o al reconstruir); se navega con `navigate(página, argumento)` y las páginas con `requires_session` exigen sesión. Teclado propio `widgets/virtual_keyboard.py`: aparece al enfocar un campo (`focusChanged`) y encoge la página (nunca tapa el campo). En modo dividido el panel ocupa toda la ventana (`ScreenManager.set_console_only`). Acciones difíciles de deshacer usan doble toque (`add_confirm_button`). Archivos vía `AdminContext.pick_file` (diálogo Qt no nativo, inyectable en tests). Todo cambio queda en la bitácora: `ctx.audit(acción, objetivo)` con textos `admin.audit.<acción>`.
- Login (`services/auth.AuthService`): argon2id; bloqueo por usuario en memoria tras `admin.max_login_attempts` fallos durante `admin.lockout_min`; los usuarios inexistentes se tratan igual (no se revela qué cuentas existen). Contraseñas nunca se registran ni se dejan en pantalla.
- **Kiosco** (`kiosk/`, Fase 8, solo con `kiosk.enabled = true`): ventanas a pantalla completa, siempre encima y que ignoran el cierre (`_AppWindow.locked`); `kiosk/keyboard_hook.KeyboardHook` (`WH_KEYBOARD_LL` en su propio hilo con bucle de mensajes Win32: Windows quita el hook si el hilo tarda > 1 s) bloquea Win, Alt+Tab/Esc/F4/Espacio y Ctrl+Esc (`should_block`, pura). Única salida: "Cerrar el programa" en el inicio del panel admin (doble toque, queda en la bitácora) → `app.exit(0)`; el supervisor no reabre con código 0. Al cerrar sesión Windows, `commitDataRequest` → `ScreenManager.unlock()`. Ctrl+Alt+Supr no se puede bloquear (Fase 10).
- Supervisor (`launcher/supervisor.py`): relanza con espera creciente (`kiosk.restart_*`); no importa Qt. Con el venv de uv cada app son 2 procesos `python.exe` (lanzador + intérprete real): matar cualquiera de los dos cuenta como cierre inesperado. Una sola app a la vez: `QLockFile` en `logs/observatorio.lock` (una segunda copia sale con 0).
- Video de contingencia (`services/contingency.ContingencyVideo`): el elegido en el admin (ajuste `contingency_video` en la tabla `app_setting`) o, si no hay, `video.contingency_path`. Se aplica sin reiniciar: `VideoPipeline.set_contingency_path` → `VideoWorker.reopen()`. El video nuevo se valida y copia en un `QThread` (`VideoImportWorker`).

## Flags de configuración clave
- `video.source`: `mock` | `rtsp` | `webcam` (cámara local `video.webcam_index`, solo pruebas/demos; el parque usa `rtsp`) · `video.rtsp_url` (contiene credenciales: nunca loguearla) · `video.failover_timeout_s = 2.5` (la contingencia aparece ~0,15 s después: medido 2,52-2,60 s, meta RNF-03 ≤ 3 s) · `video.recovery_s = 2`
- `debug = true`: HUD sobre el video (fuente activa, FPS), **F9** simula un corte de cámara y **F10** simula tener 1 sola pantalla (vista dividida) aunque haya 2 conectadas
- `vision.backend`: `torch` | `openvino` | `fake` · `vision.weights` (`.pt` o carpeta `*_openvino_model/`) · `vision.conf = 0.70` (mostrar/contar) · `vision.track_conf = 0.25` (tracker) · `vision.classes = ["bird"]` · `vision.imgsz = 640`
- `vision.device`: `auto` | `cpu` | `cuda` | `intel:gpu` (`auto` = cuda si existe → intel:gpu solo si la GPU es Intel → cpu; se registra en log). En el PC AMD, `intel:gpu` explícito usa la GPU AMD vía OpenVINO (no oficial, probado OK)
- Avistamientos = episodios de presencia por especie (`vision/sightings.py`): nuevo solo tras `cooldown_min` de ausencia; un ave quieta o re-identificada por el tracker no duplica
- Contingencia (decisión del usuario): la IA **sigue detectando** sobre el video de contingencia para mantener la interacción, pero **no suma avistamientos**. Mientras se muestra, el video lleva siempre (no solo en `debug`) el aviso "Modo contingencia – video de demostración" arriba al centro (`VideoView.set_banner`, retroalimentación docente Guía 2.3). Cada `Frame`/`DetectionResult` lleva `source` (`SourceKind.LIVE`/`CONTINGENCY`); filtrar por eso, nunca por el estado actual del supervisor
- `config.toml` es por equipo (git-ignored); partir de `config.example.toml` (dev) o `config.prod.example.toml` (parque)
- `sightings.cooldown_min` · `kiosk.enabled` (false en dev) · `kiosk.restart_delay_s` / `restart_max_delay_s` / `stable_run_s` (supervisor) · `logging.health_interval_s = 60` · `ui.inactivity_s = 60` · `ui.touch_screen_name`
- `admin.max_login_attempts = 5` · `admin.lockout_min = 5` · `admin.min_password_length = 8`

## Testing
- Lógica pura (failover, sightings, repositorios, i18n) con pytest; vistas con pytest-qt.
- Dobles de prueba en `tests/fakes.py` (`FakeSource`, `SourceSequence`, `make_frame`, `FakeAudio`), `FakeDetector` (backend `fake`) y fixture `tiny_video` (mp4 generado al vuelo); no depender de GPU, red ni de los videos de `assets/`.
- Lógica temporal con reloj inyectable (`clock=`) para testear sin `sleep`.
- Base de datos en tests: fixture `db` (SQLite migrado en `tmp_path`), constructores `make_species`/`make_question` en `tests/fakes.py`.
- Tests de vistas: llamar `QApplication.processEvents()` antes de comprobar visibilidad (los widgets nuevos se muestran en el siguiente ciclo). En páginas largas (admin) hacen falta varias pasadas (`settle()` en `test_admin_panel.py`) y desplazar hasta el botón antes de tocarlo.
- La pantalla virtual de `offscreen` mide 800×600: si un test hace clic, la consola debe caber ahí (el scroller cinético busca el widget tocado por posición de pantalla; fuera de ella el clic se pierde). Los tests de argon2 usan un `PasswordHasher` barato. Capturas de revisión visual: `QT_QPA_PLATFORM=offscreen` + `QT_QPA_FONTDIR=C:\Windows\Fonts`.
- Cada fase cierra con sus criterios de aceptación de `docs/PLAN_IMPLEMENTACION.md`.

## Pendientes conocidos
- Licencia Ultralytics AGPL-3.0: revisar con Colbún antes del despliegue.
- Modelo actual = COCO genérico ("bird"); el fine-tuning de especies locales es la Fase 9: dataset = fotos de iNaturalist revisadas en Label Studio (`training/review/`), paquete de entrenamiento para un PC NVIDIA con `training/build_dataset.py` + `training/kit/` (YOLO11s; el primer modelo solo trae 4 de las 8 aves). Evaluar sobre los videos de demostración por tramo: `uv run python scripts/eval_video.py --weights <modelo>` (tramos según `assets/videos.csv`; los videos nunca se usan para entrenar). Medido en `test_video.mp4`: garzas y taguas en la orilla ≥ 80 %, pero taguas lejanas nadando solo ~22 % (no se muestran). `yolo11s` detecta algo más que `yolov8n` a ~2× costo.
- Tests Qt con texto en modo `offscreen`: sin `QT_QPA_FONTDIR=C:\Windows\Fonts` el texto sale como cuadritos en capturas (solo afecta capturas de prueba).
- Validar ≥ 15 FPS (RNF-01) en hardware NVIDIA real; idealmente una prueba temprana al cerrar la Fase 2.
- Endurecimiento del kiosco a nivel SO (Ctrl+Alt+Supr, Assigned Access) aplazado a la Fase 10.
- Videos de demostración (`assets/test_video.mp4` = cámara en vivo simulada, `assets/contingency.mp4`): armados con `uv run --group tools python scripts/build_videos.py` a partir de `assets/videos.csv` (videos de YouTube de las 8 aves de la guía, incluidos 2 del propio Parque Angostura/Colbún; descarga con `uvx yt-dlp` a `videos/raw/`, fuera de git). Uso **solo académico** (decisión del usuario): antes de un despliegue real con Colbún, pedir permiso o reemplazarlos; fuentes en `docs/VIDEOS.md`. Un video fuente va a un solo destino (la contingencia muestra escenas distintas). **Nunca entrenar con estos videos** (el entrenamiento de la Fase 9 usa material propio). Los `.mp4` no están en git: en otro equipo, correr el mismo script. Los anteriores quedan como `assets/*_old.mp4`.
- Al reemplazar o quitar una foto, canto o video desde el admin, el archivo anterior queda en `data/media/` (no se borra: puede estar en uso). Limpieza manual si el disco se llena.
- `seed/species.json` y `seed/quiz.json` son BORRADORES por validar con el parque. Especies = lista entregada para el aprendizaje (decisión del usuario): cisne de cuello negro, gaviota de Franklin, huala, pato cuchara, pato jergón chico (*Anas flavirostris*), pato rana de pico delgado, tagua común y yeco + ficha genérica "Ave del humedal"; todas con foto y canto. Queltehue, gaviota dominicana, pato maicero y garzas quedan de baja (`active: false`). Son también las 8 clases del dataset de la Fase 9.
