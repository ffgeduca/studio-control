#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_BIN="${HOME}/.local/bin"
LOCAL_LIB="${HOME}/.local/lib"
LOCAL_APPS="${HOME}/.local/share/applications"

mkdir -p "${LOCAL_BIN}" "${LOCAL_LIB}" "${LOCAL_APPS}"

chmod 755 \
    "${SCRIPT_DIR}/neewer-pl81" \
    "${SCRIPT_DIR}/neewer-pl81-gui" \
    "${SCRIPT_DIR}/studio-control" \
    "${SCRIPT_DIR}/install.sh"

ln -sfn "${SCRIPT_DIR}/neewer_pl81.py" "${LOCAL_LIB}/neewer_pl81.py"
ln -sfn "${SCRIPT_DIR}/obs_ws_client.py" "${LOCAL_LIB}/obs_ws_client.py"
ln -sfn "${SCRIPT_DIR}/prompter_window.py" "${LOCAL_LIB}/prompter_window.py"
ln -sfn "${SCRIPT_DIR}/neewer-pl81" "${LOCAL_BIN}/neewer-pl81"
ln -sfn "${SCRIPT_DIR}/neewer-pl81-gui" "${LOCAL_BIN}/neewer-pl81-gui"
ln -sfn "${SCRIPT_DIR}/studio-control" "${LOCAL_BIN}/studio-control"

cat > "${LOCAL_APPS}/studio-control.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Studio Control
GenericName=Centro de control de estudio
Comment=Control unificado para Neewer PL81 Pro, OBSBOT Tiny SE y Micrófono
Exec=${LOCAL_BIN}/studio-control
Icon=camera-web
Terminal=false
Categories=AudioVideo;Utility;
Keywords=studio;neewer;obsbot;microfono;obs;luz;camara;
StartupWMClass=org.local.StudioControl
EOF

cat > "${LOCAL_APPS}/neewer-pl81.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Neewer PL81 Pro
GenericName=Control de foco LED USB
Comment=Controla encendido, brillo y temperatura del foco Neewer PL81 Pro por USB
Exec=${LOCAL_BIN}/neewer-pl81-gui
Icon=brightness-high
Terminal=false
Categories=AudioVideo;Utility;
Keywords=neewer;pl81;luz;foco;led;light;
StartupWMClass=org.local.NeewerPL81
EOF

echo "Instalación completada en ${LOCAL_BIN} y ${LOCAL_APPS}."
