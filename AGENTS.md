# AGENTS.md — Studio Control (Linux / GTK4)

> **Nota para el agente:** Si existe `LOCAL_STUDIO.md` en la raíz de este directorio (ignorado por Git), léelo antes de trabajar en cambios relacionados con OBS Studio, escenas, fondos o dispositivos locales.

---

## 1. Propósito y estructura del repositorio

**Studio Control** es un centro de control unificado en **Python + GTK4** pensado para **Arch Linux + KDE Plasma (Wayland)**, sin dependencias externas de Python para el puerto serie:

- `studio-control`: aplicación unificada GTK4 con pestañas para **Luz Neewer**, **Cámara OBSBOT** y **Micrófono**, más barra rápida (**Modo Estudio**, **Fin de sesión** y lanzador de **OBS Studio**).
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
- **Control en vivo (`ioctl` V4L2 directo):** el joystick 2D (`pan_speed`/`tilt_speed`), zoom (`0–12`), centrado y los 3 presets PTZ (`P1`, `P2`, `P3`) usan llamadas V4L2 directas (`< 1 ms`) para evitar retardo o desincronización del gimbal.
- **Controles avanzados (`obsbot-cli`):** Seguimiento IA, Modo IA, Encuadre, Velocidad, Auto-Zoom, FOV, HDR, Enfoque y Exposición facial se envían de forma coalescida sincronizando primero la posición V4L2 actual.
- **Regla crítica de convivencia:** `studio-control` **NUNCA** debe abrir el flujo de vídeo V4L2 ni lanzar la vista previa de `obsbot-gui` mientras OBS Studio o un navegador estén usando la cámara; evita bloqueos exclusivos del dispositivo y cierres inesperados (`SIGSEGV` en `obsbot-gui`).
- **Antiparpadeo eléctrico:** frecuencia de red `50_hz` persistida mediante `cameractrlsd.service` (`~/.config/hu.irl.cameractrls/`).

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

### KDE Plasma / KWin (Wayland)
- Mantener los identificadores de aplicación (`application_id`) `org.local.StudioControl` y `org.local.NeewerPL81` sin cambios para conservar activas las reglas de exclusión de capturas (`excludefromcapture=true`) en OBS y videollamadas.

---

## 4. Líneas futuras de mejora para `studio-control`

- Control directo de OBS Studio vía `obs-websocket` (cambio de escenas, iniciar/detener grabación, activar/desactivar cámara virtual y alternar fondos/filtros desde la propia barra rápida).
- Conmutador rápido de perfil de audio **Grabación OBS** vs **Videollamada (Teams/Chrome)** que coordine EasyEffects automáticamente para evitar doble procesado.
- Gestor visual de perfiles de fondo, marcos e insignias configurables por el usuario para la escena de cámara.
