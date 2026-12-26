# Política de seguridad

## Notificación de vulnerabilidades

Si detectas un fallo de seguridad en **Studio Control**, no abras una incidencia pública.

Notifícalo de forma privada mediante **Private Vulnerability Reporting** en GitHub:

1. Abre el repositorio en GitHub.
2. Accede a la pestaña **Security → Advisories**.
3. Pulsa **Report a vulnerability** y describe el problema junto con los pasos mínimos para reproducirlo.

## Configuración local y credenciales

Este proyecto no almacena credenciales ni datos personales en el repositorio. Los archivos locales con información sensible se guardan fuera del control de versiones en `~/.config/studio-control/` (o bajo `$XDG_CONFIG_HOME/studio-control/`):

- `~/.config/studio-control/obs.json`: contiene la dirección, el puerto y la contraseña de acceso al servidor `obs-websocket` v5 de OBS Studio.
- `~/.config/studio-control/prompter.json`: contiene textos, escaletas y preferencias personales de la ventana **Studio Control — Guion**.

Recomendaciones básicas:

- Mantén ambos archivos con permisos restrictivos (`chmod 600 ~/.config/studio-control/obs.json ~/.config/studio-control/prompter.json`).
- No los añadas ni los compartas en repositorios Git, capturas o registros públicos.
- Configura el servidor `obs-websocket` de OBS Studio para escuchar únicamente en `127.0.0.1` salvo que necesites acceso controlado en red local.
