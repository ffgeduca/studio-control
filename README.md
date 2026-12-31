# Studio Control (Linux / GTK4)

Centro de control unificado en **GTK4** para escritorio Linux (pensado para **Arch Linux + KDE Plasma Wayland**), sin dependencias externas de Python para el puerto serie:

1. **Luz Neewer PL81 Pro (USB dongle 2,4 GHz CH340 `1a86:7523`):**
   - App unificada (`studio-control`), app independiente (`neewer-pl81-gui`) y CLI (`neewer-pl81`).
   - Encendido/apagado, brillo (`0–100 %`), temperatura (`2900–7000 K`) y 5 perfiles rápidos (`Fría`, `Luz día`, `Tarde`, `Atardecer`, `Vela`).
2. **Webcam OBSBOT Tiny SE:**
   - Encendido y apagado rápido (**modo reposo/privacidad**) mediante UVC Extension Unit directo (`ioctl`), integrado en la ventana principal, la botonera, el **modo estudio** y el **fin de sesión** sin bloquear OBS Studio ni el navegador.
   - **Joystick 2D** y **zoom** instantáneos por **V4L2 directo (`ioctl`)** en menos de 1 ms, compatibles con OBS Studio / navegador abiertos sin bloquear la cámara ni sufrir retardo.
   - Botón de centrado rápido, conmutador de autoenfoque (`AF`) y **3 presets de encuadre (`P1`, `P2`, `P3`)** con lectura real de actitud por UVC XU y límite seguro de inclinación.
   - Controles de seguimiento IA, modo IA, encuadre, velocidad, autozoom, FOV, HDR, enfoque y exposición facial sincronizados mediante `obsbot-cli`.
3. **Micrófono (PipeWire + EasyEffects):**
   - Detección automática de entradas de audio y selección del micrófono predeterminado.
   - Silencio y ganancia del micrófono principal.
   - Control de **EasyEffects** en segundo plano y carga rápida de perfiles de entrada guardados en `~/.local/share/easyeffects/input/`.
4. **Botonera compacta y control de OBS Studio (`Studio Control — Botonera`):**
   - Cliente **OBS WebSocket v5** (`obs_ws_client.py`) con reconexión automática, autenticación SHA-256/Base64 y filtrado de escenas auxiliares con prefijo `_`.
   - **Escenas OBS:** ordenación natural por prefijo numérico en una fila de iconos vectoriales dibujados con Cairo (portada, cámara completa, pantalla y cámara PiP, solo pantalla y cierre), con nombre completo en el *tooltip* y barra de estado.
   - **Salida OBS:** grabación con contador (`REC`), pausa/reanudar, marcador de cortes en archivo `.txt` y cámara virtual (`VCam`).
   - **Estudio:** silencio de micrófono, reposo físico de la cámara, foco Neewer, conmutador de miniaturas del panel de KDE Plasma (activación y desactivación manual desde la botonera) y acceso al guion.
   - **Cámara:** `P1`, `P2`, `P3`, centrado rápido, seguimiento IA y autoenfoque (`AF`).
5. **Guion y teleprompter (`Studio Control — Guion`):**
   - Ventana flotante auxiliar (`prompter_window.py`) con **dos modos y textos independientes**: **Escaleta** (resaltado y salto rápido entre encabezados `#` y `##`) y **Prompter** (desplazamiento automático suave, velocidad ajustable y arranque opcional al grabar en OBS).
   - Transparencia real solo en el fondo (`55 %–100 %`) manteniendo el texto opaco, modo **Editar / Lectura**, barra superior replegable, atajos de teclado (`Espacio`, `↑`/`↓`, `RePág`/`AvPág`, `+`/`-`) y carga de archivos `.md` / `.txt`.
6. **Barra rápida:** modo estudio, fin de sesión, lanzador de **OBS Studio** y accesos directos a la botonera y al guion.

---

## Capturas

| Botonera compacta | Guion (modo escaleta) |
| :---: | :---: |
| <img src="docs/botonera.png" alt="Botonera compacta" width="280"> | <img src="docs/guion-escaleta.png" alt="Guion en modo escaleta" width="380"> |

| Guion (modo prompter) | Luz Neewer PL81 Pro |
| :---: | :---: |
| <img src="docs/guion-prompter.png" alt="Guion en modo prompter" width="380"> | <img src="docs/luz-neewer.png" alt="Control de foco Neewer PL81 Pro" width="380"> |

| Cámara OBSBOT Tiny SE | Micrófono (PipeWire y EasyEffects) |
| :---: | :---: |
| <img src="docs/camara-obsbot.png" alt="Control de cámara OBSBOT Tiny SE" width="380"> | <img src="docs/microfono.png" alt="Control de micrófono PipeWire y EasyEffects" width="380"> |

---

## Requisitos en Arch Linux

```bash
sudo pacman -S --needed python python-gobject python-cairo gtk4 pipewire-pulse v4l-utils python-websockets
```

*(El cliente `obs-websocket` v5 de la botonera requiere `python-websockets` en versión **≥ 13**).*

Opcionales (según los módulos que utilices):
- `obsbot-camera-control` (AUR, aporta `obsbot-cli` para los ajustes IA/HDR/FOV de OBSBOT).
- `cameractrls` (`cameractrlsgtk4`, ajustes avanzados de color y exposición de la cámara).
- `easyeffects` + `lsp-plugins-lv2` (procesado de voz en tiempo real).
- `obs-studio` (con servidor WebSocket v5 activado para la botonera).
- `qdbus6` (incluido en KDE Plasma 6, para conmutar las miniaturas del panel).

---

## Compatibilidad y avisos

- **Entorno probado:** **Arch Linux + KDE Plasma 6 (Wayland)**.
- **OBSBOT Tiny SE:** los comandos UVC XU directos (modo reposo/privacidad y lectura de actitud PTZ para los presets) están verificados en **OBSBOT Tiny SE** y pueden variar según el modelo o el *firmware*.
- **Dongle Neewer PL81 Pro (CH340 `1a86:7523`):** el identificador `1a86:7523` es genérico de chips CH340 y puede coincidir con otros dispositivos USB-serie; si hay varios conectados, usa `-d /dev/serial/by-id/...` en `neewer-pl81`.

---

## Instalación

1. Instala la regla `udev` para controlar el dongle USB de Neewer sin `sudo`:
   ```bash
   sudo cp udev/70-neewer-pl81.rules /etc/udev/rules.d/70-neewer-pl81.rules
   sudo udevadm control --reload-rules && sudo udevadm trigger
   sudo usermod -aG uucp "$USER"
   ```
   *(Debe llevar prefijo numérico menor a `73-` para que `TAG+="uaccess"` dé acceso inmediato sin reiniciar. Fuera de Arch Linux, el grupo de puertos serie suele ser `dialout` en lugar de `uucp`, aunque `TAG+="uaccess"` otorga acceso local automáticamente en sesiones `systemd-logind`).*

2. Enlaza los ejecutables (`~/.local/bin/`), los módulos auxiliares (`~/.local/lib/`) y crea los accesos en el menú de aplicaciones (con `StartupWMClass` configurado):
   ```bash
   ./install.sh
   ```
   *(El script crea enlaces simbólicos que apuntan al directorio clonado; no muevas ni elimines esta carpeta tras instalar).*

---

## Configuración local y OBS WebSocket

Las credenciales y los textos personales se guardan fuera del repositorio en `~/.config/studio-control/` con permisos restrictivos (`600`):
- `~/.config/studio-control/obs.json`: dirección, puerto y contraseña del servidor WebSocket de OBS Studio. Esquema mínimo:
  ```json
  {
    "host": "127.0.0.1",
    "port": 4455,
    "password": "tu_contraseña_obs"
  }
  ```
  Se recomienda restringir sus permisos con:
  ```bash
  chmod 600 ~/.config/studio-control/obs.json
  ```
- `~/.config/studio-control/prompter.json`: textos independientes de **Escaleta** y **Prompter**, tamaños de fuente, opacidad del fondo y velocidad de desplazamiento.

---

## Uso rápido por terminal (`neewer-pl81`)

```bash
neewer-pl81 on
neewer-pl81 off
neewer-pl81 toggle              # Útil para asignar a un atajo de teclado
neewer-pl81 set -b 40 -t 5600
neewer-pl81 set -p sunlight      # cold | sunlight | afternoon | sunset | candle
neewer-pl81 status
```

---

## Reglas recomendadas en KDE Plasma / KWin

En KDE Plasma 6 (Wayland), tanto la ventana principal como `Studio Control — Botonera` y `Studio Control — Guion` comparten la clase `org.local.StudioControl`:
- **Ocultar las tres ventanas en capturas y grabaciones:** clic derecho en la barra de título (o `Alt + F3`) → **Más acciones → Configurar preferencias especiales de la aplicación...** y añadir **Ocultar de las capturas y grabaciones** en modo **Forzar → Sí**; o añadir una regla permanente en `~/.config/kwinrulesrc` para `wmclass=org.local.StudioControl` con `excludefromcapture=true` y `excludefromcapturerule=2`.
- **Mantener el guion (y opcionalmente la botonera) siempre encima:** con la ventana concreta enfocada, pulsa `Alt + F3` → **Más acciones → Configurar preferencias especiales de la ventana...**, fija **Posición** y **Tamaño** en **Aplicar inicialmente** y añade **Mantener encima** en **Aplicar inicialmente → Sí** o **Forzar → Sí**.

---

## Créditos y agradecimientos

Este proyecto es una implementación propia en Python/GTK4 que se apoya en el trabajo de la comunidad de software libre:

- **[Rokkit-exe/neewerctl](https://github.com/Rokkit-exe/neewerctl)** (GPL-3.0) y **[verygeeky/neewer-hardware](https://github.com/verygeeky/neewer-hardware)**: por la ingeniería inversa y documentación del protocolo serie USB (`0x3A 0x02 0x03 ...`) y los perfiles predefinidos del foco Neewer PL81 Pro.
- **[obsbot-camera-control](https://aur.archlinux.org/packages/obsbot-camera-control)** (`obsbot-cli` / `obsbot-gui`) y **[cameractrls](https://github.com/soyersoyer/cameractrls)** (Gergo Koteles): por el control de cámaras OBSBOT y los controles V4L2 en Linux.
- **PipeWire**, **[EasyEffects](https://github.com/wwmm/easyeffects)** (Wellington Wallace) y **OBS Studio**: por el ecosistema multimedia libre en Linux.
- **GTK4**, **Cairo** y **PyGObject**: por la interfaz gráfica nativa y el renderizado vectorial.

---

## Autoría y licencia

Autoría: **ffgeduca** ([https://ffgeduca.org](https://ffgeduca.org)).

Este proyecto sigue la filosofía del software libre y de Linux y se distribuye bajo la licencia **GNU General Public License v3.0 o posterior (`GPL-3.0-or-later`)**. Cualquier persona puede usar, estudiar, modificar y compartir el software libremente, con la condición de reconocer la autoría (`ffgeduca`) y distribuir cualquier versión modificada bajo la misma licencia **GNU GPLv3 (o posterior)**, garantizando así que el proyecto y sus derivados permanezcan libres.

Consulta el texto íntegro en [`LICENSE`](LICENSE).
