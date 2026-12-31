#!/usr/bin/env bash
# Instala o actualiza MADCO DualSense para el usuario actual.
set -eu

ORIGEN="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICIO="dualsense-control.service"
ANTERIOR="dualsense-efectos.service"
APP_ID="io.github.madco_py.DualSenseControl"
DIR="${HOME:?}/.local/share/dualsense-control"
UNIDAD="$HOME/.config/systemd/user/$SERVICIO"
LANZADOR="$HOME/.local/share/applications/$APP_ID.desktop"
ICONOS="$HOME/.local/share/icons/hicolor"
ICONO="$ICONOS/scalable/apps/dualsense-control.svg"
REGLAS="/etc/udev/rules.d/70-dualsense-control.rules"
LISTA="$DIR/.instalados.sha256"
NUEVA="$DIR/.instalados.nueva"

preguntar() {   # sin respuesta (o sin terminal) equivale a "no"
    local r=""
    printf '%s [s/N] ' "$1"
    read -r r || true
    echo
    case "$r" in [sS]|[sS][iIíÍ]) return 0 ;; *) return 1 ;; esac
}
huella() { sha256sum < "$1" | cut -d' ' -f1; }

if [ "$(id -u)" -eq 0 ]; then
    echo "Ejecuta este instalador con tu usuario normal, sin sudo." >&2
    exit 1
fi
for f in dualsense_app.py dibujo_mando.py dualsense_efectos.py perfiles.json efectos.json efectos_l2.json; do
    if [ ! -f "$ORIGEN/app/$f" ]; then
        echo "Falta app/$f: la descarga está incompleta." >&2
        exit 1
    fi
done

# Dos motores a la vez se pelearían por el mando
if systemctl --user is-active --quiet "$ANTERIOR" 2>/dev/null ||
   systemctl --user is-enabled --quiet "$ANTERIOR" 2>/dev/null; then
    echo "Ya hay otro motor de efectos en este equipo: $ANTERIOR." >&2
    echo "No pueden funcionar los dos a la vez. No se ha instalado nada." >&2
    echo "Para sustituirlo, desactívalo y vuelve a ejecutar este instalador:" >&2
    echo "  systemctl --user disable --now $ANTERIOR" >&2
    exit 1
fi

echo "== Programa =="
mkdir -p "$DIR/voces" "$(dirname "$UNIDAD")" "$(dirname "$LANZADOR")" "$(dirname "$ICONO")"
: > "$NUEVA"
cd "$ORIGEN/app"
for f in *.py *.json *.wav voces/*.wav; do
    [ -f "$f" ] || continue
    case "$f" in goofy.json|sticks.json|personalizado.json|apariencia.json) continue ;; esac   # ajustes, no programa
    h="$(huella "$f")"
    if [ "${f##*.}" != py ] && [ -f "$DIR/$f" ]; then
        actual="$(huella "$DIR/$f")"
        if [ "$actual" != "$h" ] && ! grep -qxF "$actual  $f" "$LISTA" 2>/dev/null; then
            install -m 0644 "$f" "$DIR/$f.nuevo"
            echo "$h  $f" >> "$NUEVA"
            echo "  $f: conservo tu versión modificada (la nueva queda en $f.nuevo)"
            continue
        fi
    fi
    install -m 0644 "$f" "$DIR/$f"
    echo "$h  $f" >> "$NUEVA"
done
mv "$NUEVA" "$LISTA"
printf '%s\n' "$SERVICIO" > "$DIR/servicio.txt"
if [ ! -e "$DIR/.configurado" ]; then
    : > "$DIR/modo_original"
    : > "$DIR/.configurado"
    echo "  Modo original activado: los juegos ven el DualSense real."
fi
echo "  Instalado en $DIR"

echo "== Servicio, menú e icono =="
cd "$ORIGEN/sistema"
install -m 0644 dualsense-control.service "$UNIDAD"
dir_sed="$(printf '%s' "$DIR" | sed 's/[&|\\]/\\&/g')"
sed "s|@DIR@|$dir_sed|g" "$APP_ID.desktop" > "$LANZADOR"
install -m 0644 dualsense-control.svg "$ICONO"
if [ -f "$ICONOS/icon-theme.cache" ] && command -v gtk-update-icon-cache >/dev/null; then
    gtk-update-icon-cache -q -f -t "$ICONOS" || true
fi

echo "== Paquetes (opcional, necesita sudo) =="
falta=""
/usr/bin/python3 -c 'import gi' 2>/dev/null || falta="$falta python3-gi"
/usr/bin/python3 -c 'import cairo' 2>/dev/null || falta="$falta python3-cairo"
/usr/bin/python3 -c 'import gi; gi.require_version("Gtk", "4.0")' 2>/dev/null || falta="$falta gir1.2-gtk-4.0"
/usr/bin/python3 -c 'import gi; gi.require_version("Adw", "1")' 2>/dev/null || falta="$falta gir1.2-adw-1"
for c in pw-play pw-record pw-dump; do
    command -v "$c" >/dev/null || { falta="$falta pipewire-bin"; break; }
done
if [ -z "$falta" ]; then
    echo "  Está todo lo necesario."
elif command -v apt-get >/dev/null; then
    echo "  Faltan:$falta"
    # shellcheck disable=SC2086
    if preguntar "  ¿Instalarlos ahora con sudo apt-get?"; then
        sudo apt-get install $falta || echo "  No se pudieron instalar; hazlo después a mano."
    fi
else
    echo "  Faltan (nombres de Debian/Ubuntu):$falta"
    echo "  Instala los equivalentes de tu distribución."
fi

echo "== Permisos del mando (opcional, necesita sudo) =="
reglas_nuevas="$ORIGEN/sistema/70-dualsense-control.rules"
if cmp -s "$reglas_nuevas" "$REGLAS"; then
    echo "  Las reglas udev ya están instaladas."
else
    echo "  Se copiará sistema/70-dualsense-control.rules a $REGLAS"
    echo "  para usar el mando sin ser administrador."
    if preguntar "  ¿Instalar las reglas udev con sudo?"; then
        if sudo install -m 0644 "$reglas_nuevas" "$REGLAS" &&
           sudo udevadm control --reload-rules &&
           sudo udevadm trigger --subsystem-match=hidraw --subsystem-match=input --subsystem-match=misc; then
            echo "  Listo. Desconecta y vuelve a conectar el mando."
        else
            echo "  No se pudieron instalar las reglas; vuelve a ejecutar este instalador para reintentarlo."
        fi
    else
        echo "  Omitido. Si el mando no responde, vuelve a ejecutar este instalador y acéptalo."
    fi
fi

echo "== Arranque =="
if systemctl --user daemon-reload && systemctl --user enable "$SERVICIO" &&
   systemctl --user restart "$SERVICIO"; then
    echo "  Servicio $SERVICIO en marcha."
else
    echo "  No pude iniciar el servicio. Prueba: systemctl --user enable --now $SERVICIO" >&2
    exit 1
fi
echo "Terminado. Abre \"MADCO DualSense\" desde el menú de aplicaciones."
