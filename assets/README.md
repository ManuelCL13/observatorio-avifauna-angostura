# assets/

Archivos fijos de la aplicación. Los videos `.mp4` **no se guardan en git** (son pesados):
hay que copiarlos a mano en cada equipo.

| Archivo | Uso |
|---|---|
| `test_video.mp4` | Video de prueba que simula la cámara Dahua (`video.source = "mock"`). Idealmente con aves visibles. |
| `contingency.mp4` | Video educativo que se muestra en bucle si se corta la señal de la cámara por más de 3 s. |

`ui/icons/`: íconos de línea del panel de administración, de [Lucide](https://lucide.dev)
(licencia ISC, en `ui/icons/LICENSE`).

Las rutas se pueden cambiar en `config.toml` (`video.mock_path`, `video.contingency_path`).
