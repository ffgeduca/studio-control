# AGENTS.md — Studio Control (Linux / GTK4)

> **Nota para el agente:** Si existe `LOCAL_STUDIO.md` en la raíz de este directorio (ignorado por Git), léelo antes de trabajar en cambios relacionados con OBS Studio, escenas, fondos o dispositivos locales.

---

## 1. Propósito y estructura del repositorio

**Studio Control** es un centro de control unificado en **Python + GTK4** pensado para **Arch Linux + KDE Plasma (Wayland)**, sin dependencias externas de Python para el puerto serie:

- `studio-control`: aplicación unificada GTK4 con pestañas para **Luz Neewer**, **Cámara OBSBOT** y **Micrófono**, barra rápida (**Modo Estudio**, **Fin de sesión** y lanzador de **OBS Studio**), acceso rápido a **Guion** y ventana auxiliar compacta **Botonera** (`Studio Control — Botonera`).
- `prompter_window.py`: ventana auxiliar `Studio Control — Guion` (`StudioPrompterWindow`) con modos independientes **Escaleta** y **Prompter**, fondo semitransparente con texto opaco, atajos de teclado en modo Lectura y persistencia local `0600` en `prompter.json`.
- `obs_ws_client.py`: cliente `obs-websocket` v5 en segundo plano (`websockets` + hilo daemon `asyncio`, reconexión con backoff 2 s → 5 s, filtrado de escenas `_` y marcadores de corte `.txt`).
- `neewer_pl81.py`: librería Python del protocolo serie USB (`termios`, 115200 8N1) para el foco Neewer PL81 Pro; persiste estado en `$XDG_STATE_HOME/neewer-pl81/state.json`.
- `neewer-pl81`: CLI rápida (`on`, `off`, `toggle`, `set`, `status`).
- `neewer-pl81-gui`: ventana GTK4 independiente únicamente para el foco Neewer PL81 Pro.
- `install.sh`: enlaza los ejecutables en `~/.local/bin/` y `~/.local/lib/` y genera los lanzadores `.desktop` en `~/.local/share/applications/`.
- `udev/70-neewer-pl81.rules`: regla `udev` con `TAG+="uaccess"` y grupo `uucp` para acceso sin `sudo` al dongle USB.
- `LICENSE`: **GNU General Public License v3.0 o posterior (`GPL-3.0-or-later`)**.

---

## 2. Reglas de privacidad y código abierto

- **Prohibido commitear información personal o privada:** nunca incluir en archivos rastreados por Git rutas con nombres de usuario concretos, correos personales, IPs privadas, tokens de sesión de captura de pantalla/PipeWire en la configuración de OBS, claves, perfiles privados ni assets personales de marca.
- **Archivos locales ignorados:** `LOCAL_STUDIO.md` y `local-obs/` están excluidos en `.gitignore` para guardar notas del entorno concreto o copias de respaldo locales de OBS sin contaminar el historial de Git.
- **Créditos upstream:** mantener intacta la atribución a los proyectos libres en los que se apoya (`Rokkit-exe/neewerctl`, `verygeeky/neewer-hardware`, `obsbot-camera-control`, `cameractrls`, `EasyEffects`, `obs-backgroundremoval`, PipeWire, OBS Studio, GTK4/PyGObject).

---

## 3. Interacción técnica entre Studio Control, hardware y OBS Studio

### Luz Neewer PL81 Pro (dongle USB 2,4 GHz CH340 `1a86:7523`)
- Comunicación serie a `115200 8N1` mediante trama de 8 bytes (`0x3A 0x02 0x03 <encendido> <brillo> <temperatura> 0x00 <checksum>`) sin librerías externas.
- La regla `udev` debe usar un prefijo numérico menor a `73-` (p. ej. `70-neewer-pl81.rules`) para que `TAG+="uaccess"` otorgue acceso inmediato antes de `73-seat-late.rules`.

### Webcam OBSBOT Tiny SE (`3564:feff`) + OBS / Navegador
- **Encendido / reposo de privacidad (`ioctl` UVC XU directo):** el interruptor **Cámara activa** (y los botones **Modo Estudio** / **Fin de sesión**) envía paquetes del protocolo V3 mediante `UVCIOC_CTRL_QUERY` sobre el mismo nodo V4L2 (`/dev/v4l/by-id/*OBSBOT*video-index0`) sin abrir flujo de vídeo ni depender de `obsbot-cli`.
- **Control en vivo (`ioctl` V4L2 directo):** el joystick 2D (`pan_speed`/`tilt_speed`), zoom (`0–12`), centrado y el bloqueo/activación de **Autoenfoque** usan llamadas V4L2 directas (`< 1 ms`).
- **Autoenfoque / enfoque fijado (verificado en hardware):** la OBSBOT Tiny SE expone `V4L2_CID_FOCUS_AUTO` (`0x009a090c`, `focus_automatic_continuous`, bool, default `1`) y `V4L2_CID_FOCUS_ABSOLUTE` (`0x009a090a`, `0–100`) vía V4L2 sin abrir vídeo. Al poner `V4L2_CID_FOCUS_AUTO = 0` se libera `focus_absolute` (pasa de `inactive` a editable) y cambia el byte 14 del estado UVC XU (`1 → 0`), pero `focus_absolute` no refleja la posición real de la lente mientras está en AF (permanece en `0`). Por ello, para fijar el enfoque actual sin mover la lente a `0`, `studio-control` escribe únicamente `V4L2_CID_FOCUS_AUTO = 0` y no sobrescribe `V4L2_CID_FOCUS_ABSOLUTE`. Al ejecutar `obsbot-cli` (que gestiona `focus=-1`), si el usuario mantiene el AF desactivado se vuelve a comprobar y re-aplicar `V4L2_CID_FOCUS_AUTO = 0`.
- **Presets PTZ (`P1`, `P2`, `P3`):** el firmware de la OBSBOT Tiny SE no actualiza `V4L2_CID_PAN_ABSOLUTE` ni `V4L2_CID_TILT_ABSOLUTE` tras mover el gimbal por velocidad (`pan_speed`/`tilt_speed`). Por ello, al guardar un preset se lee la posición angular física real (`pitch`, `yaw`) vía Remo UVC XU (`UVCIOC_CTRL_QUERY`, `gimbalGetAttitudeInfoR`, selector 2) sin abrir vídeo, se convierte a segundos de arco V4L2 (`pan = round(yaw) * 3600`, `tilt = round(-pitch) * 3600`) y se persiste junto con `zoom_absolute` en `ptz_presets.json`; al cargar se aplica mediante controles V4L2 absolutos. Tanto el guardado como la carga validan el límite seguro de inclinación operativa (`tilt >= -180000` / `-50°`) para rechazar la postura física de reposo/privacidad, y el guardado se bloquea si la cámara está en reposo.
- **Controles avanzados (`obsbot-cli`):** Seguimiento IA, Modo IA, Encuadre, Velocidad, Auto-Zoom, FOV, HDR, Enfoque y Exposición facial se envían de forma coalescida sincronizando primero la posición V4L2 actual.
- **Regla crítica de convivencia:** `studio-control` **NUNCA** debe abrir el flujo de vídeo V4L2 ni lanzar la vista previa de `obsbot-gui` mientras OBS Studio o un navegador estén usando la cámara; evita bloqueos exclusivos del dispositivo y cierres inesperados (`SIGSEGV` en `obsbot-gui`).
  - Al cerrar la ventana (`close-request`), solo se envía parada de velocidad PTZ si el joystick estaba activo; en caso contrario no se abre `/dev/video*` ni se emiten ioctls V4L2/UVC.
  - Al pulsar **Abrir OBS Studio**, si la cámara está en reposo se despierta primero (`UVCIOC_CTRL_QUERY`) y se espera brevemente a que estabilice antes de lanzar `obs`.
  - Si OBS Studio está en ejecución, tanto desactivar **Cámara activa** como **Fin de sesión** piden confirmación explícita (`Gtk.AlertDialog`) para no cortar por accidente el flujo activo (en **Fin de sesión** se permite apagar luz y silenciar micro manteniendo la cámara activa).
  - Si la cámara está en reposo, los cambios de IA/imagen se guardan en `settings.conf` sin invocar `obsbot-cli`.
- **Antiparpadeo eléctrico:** frecuencia de red `50_hz` persistida mediante `cameractrlsd.service` (mantener en el `.ini` únicamente `power_line_frequency = 50_hz`, evitando persistir controles de zoom continuo, PTZ o formato que interfieran al reconectar).

### Micrófono + PipeWire + EasyEffects + OBS Studio
- `studio-control` gestiona fuentes PipeWire (`pactl`), ganancia/silencio y perfiles de entrada de EasyEffects (`~/.local/share/easyeffects/input/`).
- **Regla anti doble procesado:** si OBS Studio ya aplica su propia cadena de filtros en la fuente de micrófono (p. ej. `RNNoise` + `Compresor` + `Limitador`), la entrada en OBS debe apuntar directamente al micrófono hardware (`alsa_input.*`) y **no** a `EasyEffects Source`. EasyEffects se reserva para videollamadas en navegador (Teams/Meet) o como procesado exclusivo cuando OBS no filtra el audio.

### OBS Studio (33+) + Cámara Virtual + Fondo IA sin croma
- **Codificación y cámara virtual:** grabación recomendada por hardware (`NVENC`, `hybrid_mp4`, `1920×1080 @ 60 fps`, audio `48000 Hz`) y salida por cámara virtual mediante `v4l2loopback` (`exclusive_caps=1 card_label="OBS Virtual Camera"`) para compatibilidad directa con navegadores basados en Chromium.
- **Plugin `obs-backgroundremoval` (v1.4.1+):**
  - Instalado habitualmente en `/usr/lib/obs-plugins/obs-backgroundremoval.so` (cargado vía ruta legacy de OBS 33).
  - En los JSON de escena de OBS, las propiedades `useGPU` (p. ej. `"cpu"`) y `model_select` (p. ej. `"models/rvm_mobilenetv3_fp32.with_runtime_opt.ort"` o `"models/mediapipe.with_runtime_opt.ort"`) son **cadenas de texto**, nunca enteros ni booleanos.
  - Ajustes recomendados en CPU (`onnxruntime-cpu`): `stop_when_source_is_inactive: true`, `mask_every_x_frames: 2`, `numThreads: 4`, `temporal_smooth_factor: 0.85`, `enable_image_similarity: true`.
- **Arquitectura de escenas modulares para tutoriales:**
  - Escena base anidada con la fuente de cámara + filtro `background_removal` + máscara de esquinas redondeadas (`mask_filter` usando `mask_alpha_filter.effect`).
  - Reutilización de esa escena base en una escena PiP (cámara en esquina inferior derecha + marco PNG 1920×1080), una escena solo pantalla con insignia y una escena de cámara a pantalla completa sobre un fondo de estudio.
- **Regla de edición segura en OBS:** comprobar siempre `pgrep -x obs` antes de modificar archivos `.json` o `.ini` en `~/.config/obs-studio/`; nunca editar la configuración de OBS mientras esté abierto.

### Cliente `obs-websocket` v5 y ventana «Studio Control — Botonera»
- **Configuración externa:** lee `$XDG_CONFIG_HOME/studio-control/obs.json` (respaldo `~/.config/studio-control/obs.json`) con `{"host": "127.0.0.1", "port": 4455, "password": "..."}`. Nunca guardar este archivo ni contraseñas en Git. Si falta o es inválido, la aplicación sigue funcionando y la botonera muestra «OBS WebSocket sin configurar» junto con la ruta esperada.
- **Arquitectura en segundo plano (`obs_ws_client.py`):** requiere `python-websockets` y corre en un hilo daemon dedicado con su propio bucle `asyncio`. Implementa el handshake estándar v5 (`Hello` → SHA-256/Base64 → `Identify` → `Identified`), espera progresiva (2 s → 3 s → 5 s) sin trazas en consola y despacho de actualizaciones GTK4 exclusivamente mediante `GLib.idle_add`.
- **Control soportado:** escenas de la colección activa (filtrando las que empiezan por `_` y ordenadas de forma natural por prefijo numérico ascendente, conservando el orden visual OBS como respaldo), grabación y pausa con temporizador local en vivo (`REC MM:SS` / `PAUSA`), cámara virtual y **Marcar corte** (añade `MM:SS — corte` a un archivo `.txt` en la carpeta obtenida vía `GetRecordDirectory` o `<videos>/OBS` como respaldo).
- **Ventana auxiliar compacta (rediseño compacto):** se abre desde el botón **Botonera** de la cabecera principal, oculta la ventana de ajustes y usa el título exacto `Studio Control — Botonera` dentro de la misma `Gtk.Application` (`org.local.StudioControl`) para heredar automáticamente `excludefromcapture=true` en KWin. Presenta un tamaño inicial aproximado de `265×195` px (redimensionable) con botones compactos, tooltips claros y barra de estado inferior de una sola línea con elipsis (`Pango.EllipsizeMode.END`) que refleja el nombre completo de la escena activa:
  - **Cabecera compacta:** indicador de conexión `●` + botón icono de ajustes.
  - **`ESCENAS OBS`:** 1 sola fila horizontal de hasta 5 botones iguales (o 2 filas equilibradas si hay más de 5) con pictogramas vectoriales minimalistas dibujados mediante `Gtk.DrawingArea` + `cairo` (`18×18` px, usando `get_color()` para adaptarse al tema claro/oscuro y al estado activo resaltado), emparejando portada/inicio, cámara a pantalla completa, pantalla + cámara PiP, solo pantalla, cierre e icono genérico de respaldo; el nombre completo se muestra en el tooltip y en la barra de estado inferior.
  - **`SALIDA OBS`:** fila de 4 controles (`REC`/`MM:SS` con ancho cómodo y cifras tabulares, pausa, corte y botón corto `VCam` para la cámara virtual de OBS).
  - **`ESTUDIO`:** fila de 5 iconos alineados con las escenas — micrófono (rojo si silenciado), cámara física OBSBOT ON/OFF (conectada al toggle hardware UVC XU existente `obsbot_set_power` / `obsbot_is_awake`, sincronizada con la ventana principal, icono rojo en reposo y confirmación modal si OBS está abierto), luz Neewer (ámbar al encender), miniaturas del panel de KDE Plasma vía `plasma-previews`/`qdbus6` (azul si OFF) y conmutador de **Guion**.
  - **`CÁMARA`:** cuadrícula `2×3` (`P1`–`P3`, centrar, `IA`, `AF`).
  - Al cerrar la botonera desde `×` o la ventana principal, se detienen los temporizadores (incluido el prompter), se destruye la ventana oculta de guion y se cierra limpiamente la conexión WebSocket.

### Ventana «Studio Control — Guion» (`prompter_window.py`)
- **Arquitectura y KWin:** instancia `StudioPrompterWindow(Gtk.Window)` con `application=main_win.get_application()` y título exacto `Studio Control — Guion` para heredar `org.local.StudioControl` y la exclusión de capturas en KWin. Al pulsar `×` solo se oculta (`return True` en `close-request`), pausa el desplazamiento automático y guarda el estado; se destruye limpiamente únicamente al cerrar la aplicación principal o la botonera.
- **Modos independientes y aspecto:** tamaño inicial `560×220` px redimensionable, con dos buffers independientes (**Escaleta** y **Prompter**), resaltado ligero de encabezados `#` / `##` mediante `Gtk.TextTag` y transparencia real únicamente en el fondo (`rgba(18, 20, 24, <alpha>)`, configurable entre `55 %` y `100 %`, por defecto `82 %`) manteniendo el texto claro `#f3f5f7` al `100 %` de opacidad. El modo **Prompter** aplica márgenes laterales amplios y una banda guía horizontal superior cerca de la cámara.
- **Modo Editar / Lectura y controles:** conmutador **Editar / Lectura** (en *Lectura* bloquea edición accidental, permite replegar la barra de controles secundarios y habilita `Espacio` para iniciar/pausar scroll en *Prompter*, `↑`/`↓` para desplazar, `RePág`/`AvPág` para saltar entre encabezados `#`/`##` y `+`/`-` para ajustar velocidad). Incluye tamaño de fuente propio por modo (*Escaleta* `12–32` pt, *Prompter* `14–40` pt), velocidad de scroll en px/s (`10–140`, por defecto `35` px/s) con `GLib.timeout_add` a ~30 fps, indicador `● REC` / `❚❚ PAUSA`, casilla **Auto REC** (desactivada por defecto: inicia el scroll al empezar grabación en OBS si el guion está visible en *Prompter* y lo pausa al pausar/detener), carga de `.md`/`.txt` con `Gtk.FileDialog` y limpieza del buffer activo.
- **Persistencia local:** autoguardado con debounce (~1 s) y al ocultar/cerrar en `$XDG_CONFIG_HOME/studio-control/prompter.json` (respaldo `~/.config/studio-control/prompter.json`, escritura atómica con permisos `0600`, fuera de Git) almacenando `active_mode`, `notes_text`, `prompter_text`, `notes_font_size`, `prompter_font_size`, `speed_px_s`, `bg_opacity`, `auto_scroll_on_rec` y `read_only`. Todos los temporizadores `GLib.timeout_add` se cancelan en `shutdown()` / `shutdown_resources()`.

### KDE Plasma / KWin (Wayland)
- Mantener los identificadores de aplicación (`application_id`) `org.local.StudioControl` y `org.local.NeewerPL81` sin cambios para conservar activas las reglas de exclusión de capturas (`excludefromcapture=true`) en OBS y videollamadas.

---

## 4. Líneas futuras de mejora para `studio-control`

- Alternar fondos y filtros específicos de escenas en OBS Studio vía `obs-websocket` (las escenas, grabación, cámara virtual y marcadores de corte ya están integrados en `Studio Control — Botonera`).
- Conmutador rápido de perfil de audio **Grabación OBS** vs **Videollamada (Teams/Chrome)** que coordine EasyEffects automáticamente para evitar doble procesado.
- Gestor visual de perfiles de fondo, marcos e insignias configurables por el usuario para la escena de cámara.
