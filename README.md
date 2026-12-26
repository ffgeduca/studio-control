# Studio Control (Linux / GTK4)

Centro de control unificado en **GTK4** para escritorio Linux (pensado para **Arch Linux + KDE Plasma Wayland**), sin dependencias externas de Python para el puerto serie:

1. **Luz Neewer PL81 Pro (USB dongle 2,4 GHz CH340 `1a86:7523`):**
   - App unificada (`studio-control`), app independiente (`neewer-pl81-gui`) y CLI (`neewer-pl81`).
   - Encendido/apagado, brillo (`0–100 %`), temperatura (`2900–7000 K`) y 5 perfiles rápidos (`Fría`, `Luz día`, `Tarde`, `Atardecer`, `Vela`).
2. **Webcam OBSBOT Tiny SE:**
   - Encendido y apagado rápido (**modo reposo/privacidad**) mediante UVC Extension Unit directo (`ioctl`), integrado también en **Modo Estudio** y **Fin de sesión** sin bloquear OBS Studio ni el navegador.
   - **Joystick 2D** y **Zoom** instantáneos por **V4L2 directo (`ioctl`)** en menos de 1 ms, compatibles con OBS Studio / navegador abiertos sin bloquear la cámara ni sufrir retardo.
   - Botones de centrado rápido y **3 presets de encuadre (`P1`, `P2`, `P3`)**.
   - Controles de **Seguimiento IA**, **Modo IA**, **Encuadre**, **Velocidad**, **Auto-Zoom**, **FOV**, **HDR**, **Enfoque** y **Exposición facial** sincronizados mediante `obsbot-cli`.
3. **Micrófono (PipeWire + EasyEffects):**
   - Detección automática de entradas de audio y selección del micrófono predeterminado.
   - Silencio y ganancia del micrófono principal.
   - Control de **EasyEffects** en segundo plano y carga rápida de perfiles de entrada guardados en `~/.local/share/easyeffects/input/`.
4. **Barra rápida:** **Modo Estudio**, **Fin de sesión** y lanzador de **OBS Studio**.

---

## Requisitos en Arch Linux

```bash
sudo pacman -S --needed python python-gobject gtk4 pipewire-pulse v4l-utils
```

Opcionales (para las pestañas correspondientes):
- `obsbot-camera-control` (AUR, aporta `obsbot-cli` para los ajustes IA/HDR/FOV de OBSBOT).
- `easyeffects` + `lsp-plugins-lv2` (procesado de voz en tiempo real).
- `obs-studio`.

---

## Instalación

1. Instala la regla `udev` para controlar el dongle USB de Neewer sin `sudo`:
   ```bash
   sudo cp udev/70-neewer-pl81.rules /etc/udev/rules.d/70-neewer-pl81.rules
   sudo udevadm control --reload-rules && sudo udevadm trigger
   sudo usermod -aG uucp "$USER"
   ```
   *(Debe llevar prefijo numérico menor a `73-` para que `TAG+="uaccess"` dé acceso inmediato sin reiniciar).*

2. Enlaza los ejecutables y crea los accesos en el menú de aplicaciones:
   ```bash
   ./install.sh
   ```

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

## Ocultar la ventana en capturas de pantalla (KDE Plasma / KWin)

En KDE Plasma 6 (Wayland), puedes evitar que **Studio Control** aparezca en capturas o grabaciones de **OBS Studio** o **Teams**:
- Clic derecho en la barra de título de la ventana → **Más acciones → Excluir de capturas de pantalla**; o
- Añadir una regla permanente en `~/.config/kwinrulesrc` para `wmclass=org.local.StudioControl` con `excludefromcapture=true` y `excludefromcapturerule=2`.

---

## Créditos y agradecimientos

Este proyecto es una implementación propia en Python/GTK4 que se apoya en el trabajo de la comunidad de software libre:

- **[Rokkit-exe/neewerctl](https://github.com/Rokkit-exe/neewerctl)** (GPL-3.0) y **[verygeeky/neewer-hardware](https://github.com/verygeeky/neewer-hardware)**: por la ingeniería inversa y documentación del protocolo serie USB (`0x3A 0x02 0x03 ...`) y los perfiles predefinidos del foco Neewer PL81 Pro.
- **[obsbot-camera-control](https://aur.archlinux.org/packages/obsbot-camera-control)** (`obsbot-cli` / `obsbot-gui`) y **[cameractrls](https://github.com/soyersoyer/cameractrls)** (Gergo Koteles): por el control de cámaras OBSBOT y los controles V4L2 en Linux.
- **PipeWire**, **[EasyEffects](https://github.com/wwmm/easyeffects)** (Wellington Wallace) y **OBS Studio**: por el ecosistema multimedia libre en Linux.
- **GTK4** y **PyGObject**: por la interfaz gráfica nativa.

---

## Licencia

Distribuido bajo la licencia **GNU General Public License v3.0 o posterior (`GPL-3.0-or-later`)**. Consulta el archivo [LICENSE](LICENSE) para más detalles.
