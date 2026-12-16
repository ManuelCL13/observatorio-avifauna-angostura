# ESPECIFICACIÓN TÉCNICA Y ARQUITECTURA: OBSERVATORIO INTELIGENTE DE AVIFAUNA

> **Actualización (24-11-2026):** este documento es la especificación original. El equipo de procesamiento definitivo es una **NVIDIA Jetson Orin Nano Super** (Linux ARM), en reemplazo del computador Windows con RTX 5090 descrito en la sección 2. El estado vigente está en `docs/ARQUITECTURA.md`.

## 1. CONTEXTO INSTITUCIONAL Y ENTORNO OPERATIVO
- **Organización y Recinto**: Proyecto de ingeniería para el Centro de Visitantes del Parque Angostura (Colbún S.A.), ubicado en el Embalse Angostura (Biobío, Chile).
- **Finalidad**: Sistema interactivo desasistido de educación y divulgación ambiental sobre la avifauna del humedal. Reemplaza la observación pasiva tradicional por reconocimiento visual autónomo e interacción educativa accesible.
- **Paradigma**: 100% Cómputo en el Borde (Edge Computing local / On-Premise). Sin conexión obligatoria a internet, sin servidores remotos ni cobros por API cloud.

---

## 2. INFRAESTRUCTURA DE HARDWARE Y ARQUITECTURA FÍSICA
- **Equipo de Procesamiento**: Computador de sala Windows (potencial equipo All-in-One o desktop corporativo), con aceleración gráfica por GPU dedicada (NVIDIA GeForce RTX 5090 o similar).
- **Captura de Video**: Cámara domo exterior Dahua preexistente conectada a la subred local, transmitiendo vía protocolo estándar RTSP.
- **Mando Físico**: Consola de vigilancia Dahua NKB1000 con joystick triaxial preexistente en sala para manipulación PTZ.
- **Topología de Pantallas (Dual-Display)**:
  - **Pantalla 1 (Muro - Visualizador Público / Gran Formato)**: Proyección limpia del flujo de video en vivo (o contingencia) con recuadros delimitadores (*bounding boxes*) y nombres de especies detectadas por IA. No táctil.
  - **Pantalla 2 (Mesa / Podio - Consola Interactiva Táctil)**: Interfaz táctil ergonómica al alcance de la mano. Contiene el catálogo de especies, avistamientos del día, fichas biológicas, reproducción de cantos, Quiz de Quíbar y selector de idioma.
  - **Modo Degradado / Monomonitor**: Si el sistema operativo detecta una sola pantalla conectada, el software debe adaptarse dinámicamente a pantalla dividida (*split-screen*: 70% video a la izquierda, 30% panel interactivo a la derecha).

---

## 3. REQUERIMIENTOS FUNCIONALES (RF)
1. **Arranque Autónomo y Modo Kiosco (RF-01)**:
   - Inicio automático al encender el equipo (*on-boot*).
   - Ejecución en pantalla completa permanente sin barras de ventanas.
   - Bloqueo de atajos del sistema operativo (Alt+Tab, Alt+F4, Ctrl+Esc, tecla Windows).
   - Temporizador de inactividad de 60 segundos: si el visitante no toca la pantalla, se reinicia automáticamente la vista al inicio.
2. **Ingesta y Streaming RTSP Desacoplado (RF-02)**:
   - Conexión continua a la URL RTSP de la cámara Dahua.
   - Buffer optimizado de baja latencia para evitar retraso acumulado (*frame lag*).
3. **Módulo de Contingencia Automática / Failover (RF-11)**:
   - Monitoreo continuo de la salud del enlace RTSP.
   - Si no se reciben fotogramas por más de 3 segundos (corte de energía o red en humedal), conmuta de forma transparente e instantánea a un video educativo local en bucle (`assets/contingency.mp4`).
   - Retorno automático y limpio a la transmisión en vivo tan pronto se restablezca el flujo RTSP.
4. **Inferencia Visual de Avifauna por IA (RF-04, RF-05)**:
   - Procesamiento local de fotogramas mediante Ultralytics YOLOv8 (modelo base `yolov8n` / transfer learning con avifauna local: Taguas, Patos jergón, Patos maicero, Garzas).
   - Dibujado dinámico de recuadros (*bounding boxes*) y etiquetas con nombre común solo si la confianza es ≥ 70%.
   - Inferencia simultánea de múltiples ejemplares independientes.
   - Lógica de persistencia temporal: si un ave se queda inmóvil durante minutos en el encuadre, se mantiene el recuadro visual pero no se satura ni duplica la lista de «Avistamientos de la jornada».
5. **Fichas Pedagógicas y Reproducción de Cantos (RF-06, RF-07)**:
   - Despliegue de ficha sintética al tocar un ave detectada o seleccionarla del catálogo: nombre común, científico, hábitat, alimentación, tamaño de ave y estado de conservación.
   - Botón interactivo de audio para reproducir la vocalización o canto característico (`.mp3` local) por los parlantes de sala, deteniéndose de inmediato al cambiar de vista.
6. **Soporte Multilingüe Dinámico (RF-08)**:
   - Selector dinámico de idioma en pantalla para alternar instantáneamente entre **Español** e **Inglés**.
   - Arquitectura desacoplada basada en diccionarios (`locales/es.json` y `locales/en.json`) para todos los textos, fichas, preguntas y botones.
7. **Dinámica Lúdica: Quiz de Quíbar (RF-09)**:
   - Trivia interactiva de opción múltiple contextualizada con la mascota oficial del parque (**Quíbar**).
   - Preguntas breves sobre avifauna, hábitat y conservación.
   - Retroalimentación formativa inmediata por respuesta y puntaje final educativo.
8. **Módulo de Administración Local Protegido - CRUD (RF-12, RF-13, RF-14)**:
   - Panel administrativo accesible mediante credenciales locales cifradas (sin conexión a internet).
   - CRUD para crear, editar o dar de baja fichas de aves, fotografías y archivos de cantos.
   - Mantenedor para editar preguntas y alternativas del Quiz.
   - Selector y previsualizador local del video de contingencia (`.mp4`).
   - Cambios con efecto inmediato sin requerir recompilar el software ni reiniciar la aplicación.

---

## 4. REQUERIMIENTOS NO FUNCIONALES Y ACCESIBILIDAD (RNF & WCAG 2.1)
1. **Rendimiento e Inferencia (RNF-01)**:
   - Tasa de refresco objetivo ≥ 15 FPS en procesamiento continuo con YOLOv8.
2. **Latencia de Interfaz (RNF-02)**:
   - Tiempo de respuesta de la interfaz táctil ante pulsaciones ≤ 300 ms.
3. **Disponibilidad Continua (RNF-03)**:
   - Estabilidad para operar sin colapso ni fugas de memoria (*memory leaks*) durante jornadas de al menos 8 horas continuas.
4. **Accesibilidad Física y Visual - Pautas WCAG 2.1 Nivel AA (RNF-04)**:
   - **Contraste de Color**: Ratio mínimo de contraste de 4.5:1 para textos normales sobre fondo, garantizando lectura en ambientes de iluminación diurna.
   - **Tamaño de Objetivos Táctiles**: Todos los botones, iconos de audio y elementos interactivos deben tener un área mínima de **44 x 44 píxeles** (WCAG Target Size).
   - **Ergonomía Adaptada**: Disposición de controles al alcance de usuarios de baja estatura, niños o visitantes en silla de ruedas (eliminando la barrera del podio alto actual).
   - **Tipografía**: Fuentes sans-serif de alta legibilidad y jerarquía visual limpia.
5. **Mantenibilidad y Persistencia (RNF-07)**:
   - Capa de datos desacoplada del código fuente usando SQLite embebido o archivos estructurados JSON para contenidos y configuraciones.

---

## 5. REGLAS DE CONCURRENCIA Y ARQUITECTURA TÉCNICA
- **Stack Base**: Python 3.10+, PySide6 (Qt para Python), OpenCV (`cv2`), Ultralytics YOLOv8.
- **Multithreading Estricto**:
  - Hilo Principal (GUI): Maneja exclusivamente la interfaz PySide6 y la interacción táctil. Nunca debe ser bloqueado por llamadas de red o procesamiento pesado.
  - Hilo de Captura RTSP (`VideoWorker`): Decodifica el video de la cámara o video mock y emite fotogramas mediante señales Qt (`Signal(QImage)` o `Signal(np.ndarray)`).
  - Hilo de Inferencia (`InferenceWorker`): Ejecuta el modelo YOLOv8 sobre fotogramas seleccionados (drop-frame si la tasa de inferencia es menor a la tasa de video para evitar cola de retardo).
  - Hilo de Supervisión / Failover: Watchdog que detecta ausencia de frames (>3 s) y conmuta la fuente.
- **Modo Simulación / Desarrollo Offline (Mocking)**:
  - El sistema debe admitir una bandera de configuración (`DEBUG = True` o `MOCK_CAMERA = True`) que permita correr la aplicación utilizando un archivo de video local en bucle (`assets/test_video.mp4`), emulando la cámara Dahua para desarrollo y pruebas en cualquier PC sin acceso a la red de Parque Angostura.

---

## 6. INSTRUCCIONES PARA CLAUDE CODE
Como Arquitecto de Software Senior y Tech Lead de este proyecto:
1. **Analiza esta especificación** y evalúa la viabilidad técnica del stack.
2. **Hazme recomendaciones técnicas y preguntas de refinamiento**:
   - ¿Qué gestor de estado recomiendas para PySide6 en este flujo?
   - ¿Qué librería de audio (`QSoundEffect`, `QMediaPlayer` o `pygame.mixer`) ofrece menor latencia sin dependencias conflictivas?
   - ¿Cómo estructurarías el gestor de eventos de Modo Kiosco para Windows sin requerir permisos de administrador elevados?
   - ¿Qué estructura de base de datos recomiendas: SQLite con Peewee/SQLAlchemy o archivos JSON normalizados con validación Pydantic?
3. **Propón la estructura definitiva de directorios del proyecto**.
4. **Genera el archivo `CLAUDE.md` definitivo** optimizado para las futuras sesiones de desarrollo de Claude Code.