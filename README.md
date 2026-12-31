# MADCO DualSense: control del DualSense para Linux

**English summary.** MADCO DualSense is an unofficial Linux app for the DualSense controller. A background service adds adaptive trigger effects, vibration and light bar effects based on the profile you choose, and a GTK 4 window lets you change profiles and settings. It works over USB and Bluetooth, installs in your home folder, and asks before using `sudo`. The interface is in Spanish. To install it, run `bash instalar.sh`; to remove it, run `bash desinstalar.sh`. Some light effects flash quickly: read the [photosensitivity warning](#aviso-de-fotosensibilidad) first. This project is not affiliated with or endorsed by Sony Interactive Entertainment or Tesla.

---

![Ventana principal de MADCO DualSense](docs/captura.png)

![La misma ventana en modo oscuro](docs/oscuro.png)

## Qué hace

- **Gatillos adaptativos:** disparo, ráfaga, arco, acelerador, freno, latido y otros efectos para R2 y L2.
- **Vibración:** responde a los botones, los sticks y los gatillos según el perfil.
- **Luces:** un color por perfil. También puedes elegirlo desde el mando: mantén pulsado el botón PS y gira el stick derecho. PS + X recupera el color original.
- **Modos divertidos:** reacciones al lanzar o sacudir el mando, música, sirena, circo y modo dormilón. Se activan por separado.
- **Servicio en segundo plano:** los efectos siguen activos con la ventana cerrada y el mando se detecta al reconectarlo.

Los efectos se calculan a partir de lo que haces con el mando. La aplicación no lee información de los juegos.

## Aviso de fotosensibilidad

Algunos modos (sirena, terremoto, circo, música y el despertar del modo dormilón) hacen parpadear las luces del mando con rapidez, en algunos casos más de 10 veces por segundo. No los uses si tú o alguien cercano tiene epilepsia fotosensible o molestias con luces intermitentes.

## Requisitos

- Linux con systemd y PipeWire.
- Un núcleo con el controlador `hid-playstation` (Linux 5.12 o posterior).
- GTK 4.12 y libadwaita 1.4 o posteriores (Ubuntu 24.04, Debian 13 o más nuevos).
- En Debian o Ubuntu, estos paquetes:

```bash
sudo apt install python3-gi python3-cairo gir1.2-gtk-4.0 gir1.2-adw-1 pipewire-bin
```

| Mando | Estado |
| --- | --- |
| DualSense (054C:0CE6) | Compatible por USB y Bluetooth |
| DualSense Edge (054C:0DF2) | Se reconoce, pero **no se ha probado**. Sus botones adicionales no tienen funciones |

## Instalación

Descarga el repositorio, abre una terminal en su carpeta y ejecuta:

```bash
bash instalar.sh
```

No lo ejecutes con `sudo`. El programa se copia a `~/.local/share/dualsense-control`. El instalador pregunta antes de los dos pasos que necesitan permisos de administrador: instalar los paquetes que falten y copiar las reglas udev. Después de instalar las reglas, desconecta y vuelve a conectar el mando.

Si encuentra el servicio `dualsense-efectos`, de una versión anterior, se detiene sin instalar nada: dos motores no pueden controlar el mismo mando.

## Actualización

Descarga la versión nueva y vuelve a ejecutar `bash instalar.sh`. Tus ajustes se conservan. Si habías modificado un archivo incluido, como `perfiles.json`, se mantiene tu versión y la nueva se guarda al lado con la extensión `.nuevo`.

## Desinstalación

```bash
bash desinstalar.sh
```

Elimina el programa, el servicio, la entrada del menú y el icono. Pregunta antes de borrar tus ajustes y de quitar las reglas udev. No desinstala paquetes del sistema.

## Perfiles

Un perfil reúne el color, el comportamiento de R2 y L2, y efectos adicionales como recarga, pasos o salto. Elige uno en la ventana y se aplicará en menos de medio segundo. También puedes sustituir solo el efecto de R2 o de L2 sin cambiar de perfil.

Los perfiles están en `perfiles.json` y los efectos sueltos en `efectos.json` (R2) y `efectos_l2.json` (L2), dentro de `~/.local/share/dualsense-control`. Este es un perfil mínimo:

```json
{
  "id": "mi_perfil",
  "nombre": "Mi perfil",
  "descripcion": "Gatillo de disparo y L2 libre.",
  "color": [0, 100, 255],
  "r2": { "tipo": "disparo", "umbral": 70, "rafaga": false, "fuerza": 255 },
  "l2": { "tipo": "libre" }
}
```

Si `perfiles.json` está vacío o tiene un error, el servicio lo indica en el registro y sigue con el último perfil válido o con uno básico.

### Modo original y mando virtual

El archivo `modo_original` decide qué ven los juegos. El instalador lo crea la primera vez.

| | Modo original (con el archivo) | Mando virtual (sin el archivo) |
| --- | --- | --- |
| Lo que ve el juego | El DualSense real | Un mando de Xbox 360 |
| Vibración propia del juego | Disponible si el juego la admite; puede mezclarse con los efectos | No disponible |
| Sensibilidad de los sticks | Sin efecto | Disponible |
| El dibujo sigue lo que pulsas | Sí | No |
| Girar inclinando el mando | Sin efecto | Disponible en perfiles con volante |

Para pasar al mando virtual:

```bash
rm ~/.local/share/dualsense-control/modo_original
systemctl --user restart dualsense-control
```

Para volver al modo original:

```bash
touch ~/.local/share/dualsense-control/modo_original
systemctl --user restart dualsense-control
```

## Permisos

El servicio se ejecuta con tu usuario, no como administrador. Las reglas de `sistema/70-dualsense-control.rules` dan acceso a la persona con la sesión local activa a:

- `hidraw` del mando, para enviar vibración, gatillos y luces;
- los dispositivos de entrada del mando, para leer botones, movimiento y panel táctil;
- `uinput`, para crear el mando virtual.

Estos permisos se aplican a todos los programas de tu sesión, no solo a este. En particular, el acceso a `uinput` permite crear dispositivos de entrada virtuales. Si solo vas a usar el modo original, puedes borrar la línea de `uinput` antes de instalar las reglas.

## Limitaciones

- **Sonido:** por USB, los sonidos salen por el altavoz del mando. Por Bluetooth, salen por la salida de audio del equipo.
- **Modo música:** mientras está activo, captura el audio que reproduce el equipo para calcular el ritmo. No usa el micrófono, no guarda la grabación y no envía nada por la red.
- **Juegos que controlan el mando:** si un juego o Steam Input también envía vibración o efectos de gatillo, pueden interferir entre sí.
- **Un solo mando:** si hay varios conectados, se usa uno.
- **Modo dormilón:** el mando despierta al moverlo. Si no hay acceso al sensor de movimiento, despierta con cualquier botón o a los 30 segundos.

## Solución de problemas

Consulta primero el estado y el registro del servicio:

```bash
systemctl --user status dualsense-control
journalctl --user -u dualsense-control -n 50
```

| Síntoma | Qué hacer |
| --- | --- |
| «Sin permiso para abrir /dev/…» | Ejecuta de nuevo `bash instalar.sh`, acepta las reglas udev y reconecta el mando |
| «No existe /dev/uinput» | Ejecuta `sudo modprobe uinput` o vuelve al modo original |
| «Esperando al mando...» | Comprueba que el mando está encendido y emparejado, o prueba con otro cable USB que transmita datos |
| No hay efectos | Comprueba que los efectos están activados en la ventana y que el perfil no es «Normal» |
| El juego no vibra o ve un mando de Xbox | Activa el modo original y reinicia el servicio |
| El sonido no sale por el mando | Conéctalo por USB. Si estaba emparejado, desconecta antes el Bluetooth |

## Licencia

El código se distribuye con la [licencia MIT](LICENSE). Los sonidos incluidos se generaron por código o con voz sintética. La melodía de circo es una síntesis propia inspirada en «Entrada de los gladiadores», de Julius Fučík (1897), obra de dominio público.

## Aviso legal

Este es un proyecto no oficial. No está afiliado a Sony Interactive Entertainment ni a Tesla, ni cuenta con su respaldo o patrocinio. DualSense y PlayStation son marcas comerciales de Sony Interactive Entertainment. Las demás marcas y nombres de juegos pertenecen a sus respectivos propietarios y se mencionan solo con fines descriptivos.
