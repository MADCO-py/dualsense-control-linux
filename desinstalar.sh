#!/usr/bin/env bash
# Quita DualSense Control. Los ajustes solo se borran si lo confirmas.
set -eu

SERVICIO="dualsense-control.service"
APP_ID="io.github.madco_py.DualSenseControl"
DIR="${HOME:?}/.local/share/dualsense-control"
ICONOS="$HOME/.local/share/icons/hicolor"
REGLAS="/etc/udev/rules.d/70-dualsense-control.rules"
LISTA="$DIR/.instalados.sha256"

preguntar() {
    local r=""
    printf '%s [s/N] ' "$1"
    read -r r || true
    echo
    case "$r" in [sS]|[sS][iIíÍ]) return 0 ;; *) return 1 ;; esac
}

if [ "$(id -u)" -eq 0 ]; then
    echo "Ejecuta este desinstalador con tu usuario normal, sin sudo." >&2
    exit 1
fi

systemctl --user disable --now "$SERVICIO" 2>/dev/null || true
rm -f "${HOME:?}/.config/systemd/user/dualsense-control.service"
systemctl --user daemon-reload 2>/dev/null || true
rm -f "${HOME:?}/.local/share/applications/${APP_ID:?}.desktop"
rm -f "${HOME:?}/.local/share/icons/hicolor/scalable/apps/dualsense-control.svg"
if [ -f "$ICONOS/icon-theme.cache" ] && command -v gtk-update-icon-cache >/dev/null; then
    gtk-update-icon-cache -q -f -t "$ICONOS" || true
fi

if [ -f "$LISTA" ]; then
    while read -r h f; do
        rm -f "${DIR:?}/${f:?}.nuevo"
        [ -f "$DIR/$f" ] || continue
        # un .json o .wav que hayas modificado cuenta como ajuste tuyo
        if [ "${f##*.}" = py ] || [ "$(sha256sum < "$DIR/$f" | cut -d' ' -f1)" = "$h" ]; then
            rm -f "${DIR:?}/${f:?}"
        fi
    done < "$LISTA"
    rm -f "${DIR:?}/.instalados.sha256" "${DIR:?}/servicio.txt"
    rm -f "${DIR:?}"/__pycache__/*.pyc
    rmdir "$DIR/__pycache__" "$DIR/voces" 2>/dev/null || true
fi
echo "Programa, servicio, menú e icono eliminados."

if [ -d "$DIR" ]; then
    echo "Quedan tus ajustes en $DIR:"
    ls -A "$DIR"
    if preguntar "¿Borrarlos también? No se puede deshacer."; then
        rm -rf "${HOME:?}/.local/share/dualsense-control"
        echo "Ajustes borrados."
    else
        echo "Ajustes conservados."
    fi
fi

if [ -f "$REGLAS" ]; then
    if preguntar "¿Quitar también las reglas udev ($REGLAS) con sudo?"; then
        if sudo rm -f /etc/udev/rules.d/70-dualsense-control.rules && sudo udevadm control --reload-rules; then
            echo "Reglas udev eliminadas."
        else
            echo "No se pudieron quitar las reglas udev." >&2
        fi
    fi
fi
echo "Terminado. Los paquetes del sistema no se han tocado."
