#!/usr/bin/env python3
"""Servicio de efectos para el DualSense (cable USB o Bluetooth).

Lee el perfil activo de perfil_activo.txt y sus ajustes de perfiles.json
(los dos en esta misma carpeta). Si cambias de perfil desde la app, el
cambio se aplica en menos de medio segundo. Si el mando se apaga o no está
conectado, espera a que vuelva.
"""
import errno, fcntl, glob, json, math, os, random, select, struct, subprocess, time, traceback, zlib

CARPETA = os.path.dirname(os.path.abspath(__file__))
PERFILES = os.path.join(CARPETA, "perfiles.json")
ACTIVO = os.path.join(CARPETA, "perfil_activo.txt")
STICKS = os.path.join(CARPETA, "sticks.json")
EFECTOS = os.path.join(CARPETA, "efectos.json")
GRITO = os.path.join(CARPETA, "grito.wav")
GRITO_MANDO = os.path.join(CARPETA, "grito_mando.wav")
CIRCO = os.path.join(CARPETA, "circo.wav")
CIRCO_MANDO = os.path.join(CARPETA, "circo_mando.wav")
CIRCO_JSON = os.path.join(CARPETA, "circo.json")
BTN_LEFT = 0x110       # clic del touchpad
DORMILON_APAGADO = os.path.join(CARPETA, "dormilon_apagado")   # si existe, el botón PS no lo duerme
BTN_PS = 0x13c         # botón PS: dormir
CICLO_RONQUIDO = 3.0   # un ronquido (grrr + fiuuu) cada 3 s, hasta que lo levantes
DESPERTAR_SEG = 5.3    # cuánto dura el despertar exagerado (lo mismo que su sonido)
MODO_ORIGINAL = os.path.join(CARPETA, "modo_original")   # si existe: sin mando virtual, el juego lee el mando real
GRITO_APAGADO = os.path.join(CARPETA, "grito_apagado")     # si existe, no reacciona al lanzarlo
PREOCUPADO_SEG = 2.5   # cuánto dura la reacción de preocupado
EFECTO_ACTIVO = os.path.join(CARPETA, "efecto_activo.txt")   # "perfil" = usar el R2 del perfil
EFECTOS_L2 = os.path.join(CARPETA, "efectos_l2.json")
EFECTO_L2_ACTIVO = os.path.join(CARPETA, "efecto_l2_activo.txt")   # "perfil" = usar el L2 del perfil
GOOFY = os.path.join(CARPETA, "goofy.json")                         # modos divertidos encendidos/apagados
APAGADO = os.path.join(CARPETA, "efectos_apagados")   # si existe, sin vibraciones/gatillos

EV_KEY, EV_ABS = 1, 3
ABS_Z, ABS_RZ = 2, 5
BOTONES = {"x": 0x130, "circulo": 0x131, "triangulo": 0x133, "cuadrado": 0x134,
           "l1": 0x136, "r1": 0x137}

DORMIR_MAX = 30.0      # sin sensor de movimiento, se despierta solo a los 30 s

# ---------- localizar el mando ----------
ID_DUALSENSE, ID_EDGE = "054C:00000CE6", "054C:00000DF2"   # el Edge usa el mismo formato de informe (sin probar)

def buscar_hidraw():
    """El hidraw del DualSense que el kernel aceptó (USB o Bluetooth)."""
    candidatos = []
    for d in glob.glob("/sys/class/hidraw/hidraw*"):
        try:
            info = open(d + "/device/uevent").read().upper()
        except OSError:
            continue
        if ID_DUALSENSE in info or ID_EDGE in info:
            candidatos.append(("DRIVER=PLAYSTATION" not in info, "/dev/" + os.path.basename(d)))
    return sorted(candidatos)[0][1] if candidatos else None

def es_usb(ruta_hidraw):
    try:
        info = open(f"/sys/class/hidraw/{os.path.basename(ruta_hidraw)}/device/uevent").read()
        return "HID_ID=0003:" in info
    except OSError:
        return False

def nombre_mando(ruta_hidraw):
    """Nombre con el que el kernel presenta este mando (DualSense o DualSense Edge)."""
    try:
        info = open(f"/sys/class/hidraw/{os.path.basename(ruta_hidraw)}/device/uevent").read().upper()
    except OSError:
        info = ""
    return "DualSense Edge Wireless Controller" if ID_EDGE in info else "DualSense Wireless Controller"

def buscar_evento(nombre="DualSense Wireless Controller"):
    for b in open("/proc/bus/input/devices").read().split("\n\n"):
        if f'N: Name="{nombre}"' in b or f'N: Name="Sony Interactive Entertainment {nombre}"' in b:   # Bluetooth o cable
            for l in b.splitlines():
                if l.startswith("H: Handlers="):
                    for h in l.split("=")[1].split():
                        if h.startswith("event"):
                            return "/dev/input/" + h

# ---------- efectos de gatillo ----------
def _bytes(modo, activas, fuerzas, frecuencia=0):
    return bytes([modo, activas & 0xFF, activas >> 8, fuerzas & 0xFF, (fuerzas >> 8) & 0xFF,
                  (fuerzas >> 16) & 0xFF, (fuerzas >> 24) & 0xFF, 0, 0, frecuencia, 0])

def g_libre():
    return bytes([0x05] + [0] * 10)

def g_arma(inicio=2, fin=3, fuerza=8):
    z = (1 << inicio) | (1 << fin)
    return bytes([0x25, z & 0xFF, z >> 8, fuerza - 1, 0, 0, 0, 0, 0, 0, 0])

def g_resistencia(posicion, fuerza):
    a = f = 0
    for i in range(posicion, 10):
        a |= 1 << i; f |= ((fuerza - 1) & 7) << (3 * i)
    return _bytes(0x21, a, f)

def g_presion(nivel):
    """Resistencia que crece con la profundidad."""
    a = f = 0
    for i in range(1, 10):
        v = max(1, round(nivel - (9 - i) * 0.5))
        a |= 1 << i; f |= ((v - 1) & 7) << (3 * i)
    return _bytes(0x21, a, f)

def g_por_zonas(fuerzas_zona):
    """Resistencia distinta en cada tramo del recorrido (10 tramos, 0 = sin resistencia)."""
    a = f = 0
    for i, v in enumerate(fuerzas_zona[:10]):
        if v > 0:
            a |= 1 << i; f |= ((min(8, v) - 1) & 7) << (3 * i)
    return _bytes(0x21, a, f)

def g_vibra(frecuencia, amplitud=8, posicion=0):
    a = f = 0
    for i in range(posicion, 10):
        a |= 1 << i; f |= ((amplitud - 1) & 7) << (3 * i)
    return _bytes(0x26, a, f, frecuencia)

class Mando:
    def __init__(self, ruta):
        self.fd = os.open(ruta, os.O_RDWR)
        self.seq = 0
        self.ultimo = None
        self.usb = es_usb(ruta)
        if self.usb:
            self.activar_altavoz()

    def _escribir(self, comun, extra_flag0=0):
        """Manda la parte común del informe con la cabecera de USB o de Bluetooth."""
        if self.usb:
            r = bytearray(48)
            r[0] = 0x02
            r[1:48] = comun
        else:
            r = bytearray(78)
            r[0] = 0x31; r[1] = (self.seq << 4) & 0xF0; r[2] = 0x10
            self.seq = (self.seq + 1) % 16
            r[3:50] = comun
            r[74:78] = struct.pack("<I", zlib.crc32(bytes([0xA2]) + bytes(r[:74])) & 0xFFFFFFFF)
        os.write(self.fd, bytes(r))

    def activar_altavoz(self):
        """Por cable: manda el sonido al altavoz interno, a todo volumen."""
        c = bytearray(47)
        c[0] = 0x20 | 0x80     # volumen del altavoz + control de audio
        c[5] = 0x64            # volumen del altavoz
        c[7] = 0x30            # salida: altavoz interno
        self._escribir(c)

    def enviar(self, izq, der, r2, l2, color, forzar=False, leds=0x04):
        """leds: los 5 LEDs blancos bajo el touchpad (bit 0 = izquierda ... bit 4 = derecha)."""
        estado = (izq, der, r2, l2, tuple(color), leds)
        if estado == self.ultimo and not forzar:
            return
        self.ultimo = estado
        c = bytearray(47)
        c[0] = 0x01 | 0x02 | 0x04 | 0x08       # vibración + hápticos + R2 + L2
        c[1] = 0x04 | 0x10                     # barra de luz + LEDs de jugador
        c[2] = der; c[3] = izq
        c[10:21] = r2
        c[21:32] = l2
        c[39] = 0x04                           # vibración v2
        c[43] = leds & 0x1F
        c[44:47] = bytes(color)
        self._escribir(c)

    def cerrar(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

# ---------- mando virtual (lo que ven los juegos) ----------
# Se presenta como un mando de Xbox 360, el más compatible. A Sober se le dice
# que ignore el DualSense real para que no vea dos mandos.
UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_ABSBIT = 0x40045564, 0x40045565, 0x40045567
UI_DEV_CREATE, UI_DEV_DESTROY, EVIOCGRAB = 0x5501, 0x5502, 0x40044590
EV_SYN = 0
# DualSense -> Xbox: Cuadrado es la X (0x133) y Triángulo la Y (0x134)
TECLAS = {0x130: 0x130, 0x131: 0x131, 0x133: 0x134, 0x134: 0x133, 0x136: 0x136, 0x137: 0x137,
          0x13a: 0x13a, 0x13b: 0x13b, 0x13c: 0x13c, 0x13d: 0x13d, 0x13e: 0x13e}
ABS_X, ABS_Y, ABS_RX, ABS_RY, ABS_HAT0X, ABS_HAT0Y = 0, 1, 3, 4, 16, 17

class Virtual:
    def __init__(self):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(self.fd, UI_SET_EVBIT, EV_ABS)
        for k in TECLAS.values():
            fcntl.ioctl(self.fd, UI_SET_KEYBIT, k)
        amax, amin, afuzz, aflat = [0] * 64, [0] * 64, [0] * 64, [0] * 64
        for a in (ABS_X, ABS_Y, ABS_RX, ABS_RY):
            amin[a], amax[a], afuzz[a], aflat[a] = -32768, 32767, 16, 128
        for a in (ABS_Z, ABS_RZ):
            amax[a] = 255
        for a in (ABS_HAT0X, ABS_HAT0Y):
            amin[a], amax[a] = -1, 1
        for a in (ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y):
            fcntl.ioctl(self.fd, UI_SET_ABSBIT, a)
        nombre = b"Microsoft X-Box 360 pad".ljust(80, b"\0")
        dev = nombre + struct.pack("<HHHHI", 0x03, 0x045E, 0x028E, 0x0114, 0)
        dev += struct.pack("<64i", *amax) + struct.pack("<64i", *amin)
        dev += struct.pack("<64i", *afuzz) + struct.pack("<64i", *aflat)
        os.write(self.fd, dev)
        fcntl.ioctl(self.fd, UI_DEV_CREATE)

    def emitir(self, tipo, codigo, valor):
        os.write(self.fd, struct.pack("llHHi", 0, 0, tipo, codigo, valor))

    def cerrar(self):
        try:
            fcntl.ioctl(self.fd, UI_DEV_DESTROY)
            os.close(self.fd)
        except OSError:
            pass

def salida_del_mando():
    """Nombre de la salida de sonido de 4 canales del DualSense (solo existe por cable)."""
    try:
        r = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=3)
        for o in json.loads(r.stdout):
            p = (o.get("info") or {}).get("props") or {}
            if str(p.get("media.class", "")).startswith("Audio/Sink") and "DualSense" in str(p.get("node.description", "")) \
                    and str(p.get("audio.channels")) == "4":
                return p.get("node.name")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None

MANDO_USB = False      # True solo si el mando funciona de verdad por cable (no en el estado mixto)
SONANDO = {}           # nombre -> proceso que está reproduciendo ese sonido (para poder cortarlo)

def callar(nombre):
    """Corta en seco un sonido que se esté reproduciendo."""
    proc = SONANDO.pop(nombre, None)
    if proc and proc.poll() is None:
        proc.terminate()

def sonar(bocinas, mando, etiqueta, nombre=None):
    """Suena por el altavoz del mando si va por cable; si no, por las bocinas de la computadora."""
    import threading
    def _hilo():
        destino = salida_del_mando() if MANDO_USB and os.path.exists(mando) else None
        orden = ["pw-play", "--target", destino, mando] if destino else ["pw-play", bocinas]
        try:
            proc = subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if nombre:
                SONANDO[nombre] = proc
            print(etiqueta, "(por el mando)" if destino else "(por las bocinas)", flush=True)
        except OSError as e:
            print("No pude reproducir el sonido:", e, flush=True)
    threading.Thread(target=_hilo, daemon=True).start()

def gritar():
    sonar(GRITO, GRITO_MANDO, "¡AAAH!")

def hablar():
    """Dice una frase al azar de las que creó crear_voces.py."""
    frases = sorted(glob.glob(os.path.join(CARPETA, "voces", "voz_*_mando.wav")))
    if frases:
        mando = random.choice(frases)
        sonar(mando.replace("_mando.wav", ".wav"), mando, "Hablando: " + os.path.basename(mando), nombre="voz")

PERSONALIZADO = os.path.join(CARPETA, "personalizado.json")
SONIDOS_DIR = os.path.join(CARPETA, "sonidos")
CODIGO_PARTE = {0x130: "x", 0x131: "circulo", 0x133: "triangulo", 0x134: "cuadrado",
                0x136: "l1", 0x137: "r1", 0x13a: "crear", 0x13b: "opciones", 0x13c: "ps",
                0x13d: "l3", 0x13e: "r3"}

class Personalizado:
    """Lo que eliges en la app: color, sonido y vibración de cada botón, dureza de L2/R2."""
    def __init__(self):
        self.datos, self.firma = {}, None
    def revisar(self):
        try:
            firma = os.path.getmtime(PERSONALIZADO)
        except OSError:
            firma = None
        if firma != self.firma:
            self.firma = firma
            try:
                self.datos = json.load(open(PERSONALIZADO, encoding="utf-8")) if firma else {}
            except (OSError, ValueError):
                self.datos = {}
    def de(self, perfil_id):
        return self.datos.get(perfil_id or "", {})

def guardar_color(perfil_id, color):
    """Guarda (o borra, con None) el color elegido para un perfil en personalizado.json."""
    try:
        datos = json.load(open(PERSONALIZADO, encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    mio = datos.setdefault(perfil_id, {})
    if color:
        mio["color"] = [int(c) for c in color]
    else:
        mio.pop("color", None)
    datos = {k: v for k, v in datos.items() if v}
    tmp = PERSONALIZADO + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f_:
        json.dump(datos, f_, ensure_ascii=False, indent=1)
    os.replace(tmp, PERSONALIZADO)

def color_de_tono(tono):
    """Tono 0-1 -> color RGB intenso (rueda de colores)."""
    import colorsys
    return [int(255 * c) for c in colorsys.hsv_to_rgb(tono % 1.0, 1.0, 1.0)]

def leer_goofy():
    base = {"susto": not os.path.exists(GRITO_APAGADO), "sixseven": False, "dormilon": False, "circo": False,
            "musica": False, "terremoto": False, "mareado": False, "sirena": False}
    try:
        return {**base, **json.load(open(GOOFY, encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        return base

class Musica:
    """Escucha lo que suena en la computadora y calcula volumen y golpes (beats)."""
    def __init__(self):
        self.proc = None
        self.nivel = 0.0       # 0-1, volumen ahora
        self.golpe_t = -10.0   # último golpe fuerte (bombo)
        self.golpes = 0
    def encender(self):
        if self.proc and self.proc.poll() is None:
            return
        import threading
        try:
            self.proc = subprocess.Popen(["pw-record", "--format", "s16", "--rate", "8000", "--channels", "1",
                                          "-P", "{ stream.capture.sink = true }", "-"],
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            print("No puedo escuchar la música:", e, flush=True)
            return
        threading.Thread(target=self._leer, args=(self.proc,), daemon=True).start()
        print("Modo música: escuchando", flush=True)
    def apagar(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc = None
        self.nivel = 0.0
    def _leer(self, proc):
        media, maximo, prev = 0.0, 1.0, 0.0
        while proc.poll() is None:
            d = proc.stdout.read(400)              # 25 ms
            if not d:
                break
            n = len(d) // 2
            m = struct.unpack("<%dh" % n, d[:n * 2])
            # graves: suavizado (paso bajo) para sentir el bombo
            graves = 0.0
            for v in m:
                prev += (v - prev) * 0.08
                graves += prev * prev
            e = math.sqrt(graves / n)
            maximo = max(e, maximo * 0.999, 300.0)
            self.nivel = min(1.0, e / maximo)
            if e > media * 1.45 and e > maximo * 0.35 and time.monotonic() - self.golpe_t > 0.18:
                self.golpe_t = time.monotonic()
                self.golpes += 1
            media = media * 0.93 + e * 0.07

MUSICA = Musica()      # uno solo para todo el servicio (sobrevive a reconexiones)

def latir(cfg, valor, st, ahora):
    """Gatillo con latido de corazón. Devuelve (efecto, izq, der, latido 0-1)."""
    tension = cfg.get("tension", 4)
    umbral = cfg.get("umbral", 40)
    if st["t"] is None and valor >= umbral:
        st["t"], st["ciclo"] = ahora, 0.0
    elif st["t"] is not None and valor < umbral - 15:
        st["t"] = None
    efecto, izq, der, latido = g_presion(tension), 0, 0, 0.0
    if st["t"] is not None:
        tiempo = ahora - st["t"]
        avance = min(1.0, tiempo / cfg.get("tiempo_acelera", 6.0))
        ppm = cfg.get("ppm_inicial", 65) + (cfg.get("ppm_maximo", 115) - cfg.get("ppm_inicial", 65)) * avance
        st["ciclo"] += (ppm / 60.0) * (ahora - st["ult"])
        fase = st["ciclo"] % 1.0
        suave = min(1.0, 0.25 + 0.75 * tiempo / cfg.get("tiempo_entrada", 2.5))   # empieza flojito
        fz = int(cfg.get("fuerza", 170) * suave)
        pulso = cfg.get("pulso_gatillo", 3)
        if fase < 0.09:                                  # "pum" fuerte
            latido, izq, der = 1.0, fz, int(fz * 0.5)
            efecto = g_presion(min(8, tension + pulso))
        elif 0.2 <= fase < 0.27:                         # "pum" suave
            latido, izq = 0.6, int(fz * 0.6)
            efecto = g_presion(min(8, tension + max(1, pulso - 1)))
    st["ult"] = ahora
    return efecto, izq, der, latido

def pulsar_duro(cfg, valor, ahora):
    """Pulsaciones duras: golpes secos y rítmicos mientras aprietas. Devuelve (efecto, fuerza motores)."""
    if valor < cfg.get("umbral", 40):
        return g_presion(cfg.get("base", 2)), 0
    periodo = cfg.get("periodo", 0.3)
    if (ahora % periodo) < cfg.get("golpe", 0.07):
        return g_resistencia(0, 8), cfg.get("fuerza", 210)
    return g_presion(cfg.get("base", 2)), 0

def cargar_sonidos():
    """Duración y volumen (cada 50 ms) de los audios propios, de procesar_audios.py."""
    try:
        return json.load(open(os.path.join(CARPETA, "sonidos.json")))
    except (OSError, ValueError):
        return {}

def nivel_en(sonido, t):
    """Volumen (0-1) del audio en el segundo t."""
    env = sonido.get("envolvente", [])
    i = int(t / 0.05)
    return env[i] if 0 <= i < len(env) else 0.0

class SinVirtual:
    """Modo original: no hay mando virtual, el juego lee el DualSense directamente."""
    def emitir(self, *a):
        pass
    def cerrar(self):
        pass

class Sticks:
    """Velocidad de los sticks (sticks.json). 1.0 = normal, 2.0 = el doble."""
    PREDETERMINADO = {"der_horizontal": 1.0, "der_vertical": 1.0,
                      "izq_horizontal": 1.0, "izq_vertical": 1.0, "zona_muerta": 0.06}

    def __init__(self):
        self.firma = None
        self.c = dict(self.PREDETERMINADO)
        self.revisar()

    def revisar(self):
        try:
            firma = os.path.getmtime(STICKS)
        except OSError:
            return
        if firma == self.firma:
            return
        self.firma = firma
        try:
            self.c = {**self.PREDETERMINADO, **json.load(open(STICKS))}
            print("Sticks:", self.c, flush=True)
        except (OSError, ValueError):
            pass

    def convertir(self, codigo, valor):
        """Valor del DualSense (0-255) -> valor del mando virtual (-32768..32767)."""
        x = (valor - 127.5) / 127.5
        zm = self.c["zona_muerta"]
        if abs(x) < zm:
            return 0
        x = (abs(x) - zm) / (1 - zm) * (1 if x > 0 else -1)   # sin salto tras la zona muerta
        clave = {ABS_X: "izq_horizontal", ABS_Y: "izq_vertical",
                 ABS_RX: "der_horizontal", ABS_RY: "der_vertical"}[codigo]
        x = max(-1.0, min(1.0, x * self.c[clave]))
        return int(x * 32767)

# ---------- perfiles ----------
PERFIL_BASICO = {"id": "normal", "nombre": "Normal", "color": [0, 100, 255]}   # si perfiles.json no sirve

class Perfiles:
    def __init__(self):
        self.ultimo_bueno = PERFIL_BASICO
        self.firma = None
        self.perfil = None

    def revisar(self):
        """Devuelve True si el perfil cambió."""
        try:
            mt = lambda r: os.path.getmtime(r) if os.path.exists(r) else 0
            firma = (os.path.getmtime(PERFILES), mt(ACTIVO), mt(EFECTOS), mt(EFECTO_ACTIVO),
                     mt(EFECTOS_L2), mt(EFECTO_L2_ACTIVO), os.path.exists(APAGADO))
        except OSError:
            return False
        if firma == self.firma:
            return False
        self.firma = firma
        try:
            lista = json.load(open(PERFILES, encoding="utf-8"))
            activo = open(ACTIVO).read().strip() if os.path.exists(ACTIVO) else "normal"
            nuevo = next((p for p in lista if p["id"] == activo), lista[0])
            nuevo = {**nuevo, "nombre": nuevo.get("nombre", nuevo["id"])}
            self.ultimo_bueno = nuevo
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
            nuevo = self.ultimo_bueno
            print(f"perfiles.json está vacío o tiene un error ({e!r}); sigo con: {nuevo['nombre']}", flush=True)
        # efecto de disparo elegido aparte: sustituye al R2 del perfil
        try:
            efecto = open(EFECTO_ACTIVO).read().strip() if os.path.exists(EFECTO_ACTIVO) else "perfil"
            if efecto and efecto != "perfil":
                e = next((x for x in json.load(open(EFECTOS, encoding="utf-8")) if x["id"] == efecto), None)
                if e:
                    nuevo = {**nuevo, "r2": e["r2"], "nombre": f"{nuevo['nombre']} + {e['nombre']}"}
                    if nuevo.get("deslizar", {}).get("boton") == "r2":
                        nuevo = {k: v for k, v in nuevo.items() if k != "deslizar"}   # R2 ya es disparo
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as ex:
            print("No pude leer los efectos:", ex, flush=True)
        # efecto de L2 elegido aparte: sustituye al L2 del perfil
        try:
            efecto = open(EFECTO_L2_ACTIVO).read().strip() if os.path.exists(EFECTO_L2_ACTIVO) else "perfil"
            if efecto and efecto != "perfil":
                e = next((x for x in json.load(open(EFECTOS_L2, encoding="utf-8")) if x["id"] == efecto), None)
                if e:
                    nuevo = {**nuevo, "l2": e["l2"], "nombre": f"{nuevo['nombre']} + {e['nombre']}"}
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as ex:
            print("No pude leer los efectos de L2:", ex, flush=True)
        if os.path.exists(APAGADO):
            nuevo = {"id": "apagado", "nombre": "(efectos apagados)", "color": [0, 100, 255]}
        self.perfil = nuevo
        print(f"Perfil: {nuevo['nombre']}", flush=True)
        return True

# ---------- bucle principal con un mando conectado ----------
def jugar(mando, entrada, perfiles, virtual, sticks, sensor=None, touchpad=None):
    p = perfiles.perfil or {}
    r2 = l2 = 0
    lx = ly = 128
    rx = ry = 128
    actividad_t = time.monotonic()   # último uso real del mando
    boton_t = -10.0        # última vez que se pulsó un botón
    apagado = os.path.exists(APAGADO)   # efectos apagados: tampoco hay modos divertidos
    movido_t = 0.0         # último momento en que el sensor notó que lo movieron
    disparo_t = apuntar_t = recarga_t = deslizar_t = salto_t = None
    tiro_t = -10.0         # último disparo (para el destello de color)
    personal = Personalizado()
    personal.revisar()
    golpe_hasta, golpe_fuerza = 0.0, 0
    ps_abajo, ps_desde = False, 0.0   # botón PS mantenido: elegir color con el stick derecho
    ps_color = None                   # color que estás eligiendo
    ps_paso = None                    # "clic" de la rueda (para el tic de vibración)
    ps_reset = False
    confirmar_t = -10.0               # momento en que se guardó el color (destello de confirmación)
    hat_y = 0
    l2_dentro = r2_dentro = False
    ciclo_latido = 0.0
    ultimo_latido_t = time.monotonic()
    latido = 0.0           # 0-1: fuerza del latido del corazón ahora mismo
    r2_pulsado = False
    hat_x = 0
    acelerar_t = None      # desde cuándo se mantiene R2 (acelerador)
    soltar_t = None        # momento en que se soltó R2 (para efectos "al soltar")
    tensar_t = None        # arco / carga: desde cuándo se mantiene R2
    suelta_t = None        # arco / carga: momento del disparo al soltar
    suelta_nivel = 0.0     # 0-1: cuánta tensión o carga tenía
    direccional = None     # None | "izq" | "der"
    direccional_t = 0.0
    paso_t = None          # momento del último paso
    pie = 0                # 0 = izquierdo, 1 = derecho
    ultimo_envio = ultima_revision = 0.0
    ax, ay, az = 0, 8192, 0   # acelerómetro (8192 = 1 g)
    caida_t = None         # desde cuándo el mando está en caída libre
    grito_t = -10.0        # último susto (lo lanzaste)
    grito_on = not os.path.exists(GRITO_APAGADO)
    inclinacion = 0.0      # grados, suavizado
    stick_x = 0            # stick izquierdo ya convertido
    ultimo_x = None        # último valor de X enviado al mando virtual
    st_l2 = {"t": None, "ciclo": 0.0, "ult": time.monotonic()}   # latido en L2
    st_r2 = {"t": None, "ciclo": 0.0, "ult": time.monotonic()}   # latido en R2
    # --- goofy modes ---
    goofy = leer_goofy()
    musica = MUSICA
    pose, poses_t, habla_t, habla_n = None, [], -10.0, 0          # six seven
    circo_t, circo = None, {"duracion": 0, "eventos": []}
    dormido, dormido_desde, ronquido_t, despertar_t = False, 0.0, 0.0, -10.0
    dormir_ya = False
    sonidos = cargar_sonidos()
    l1_abajo = r1_abajo = l3_abajo = r3_abajo = False
    sirena = False
    sacudidas, mareo_t = [], -10.0
    ultima_mag = 8192.0
    terremoto_prueba = -10.0
    fondo_t = None         # acelerador: cuándo llegaste al fondo (para el doble regreso)
    fuerte_desde = None    # acelerador: desde cuándo lo mantienes apretado fuerte
    sniper_t = None        # sniper + ráfaga: momento del tiro de francotirador
    sniper_listo = True    # se rearma al soltar
    rafaga_t = None        # sniper + ráfaga: desde cuándo estás en la segunda mitad

    while True:
        fuentes = [entrada] + [f_ for f_ in (sensor, touchpad) if f_ is not None]
        listo, _, _ = select.select(fuentes, [], [], 0.005)
        if touchpad is not None and touchpad in listo:
            try:
                dt = os.read(touchpad, 24 * 64)
            except BlockingIOError:
                dt = b""
            for i in range(0, len(dt) - 23, 24):
                _, _, t_, c_, v_ = struct.unpack("llHHi", dt[i:i + 24])
                if t_ == EV_KEY:
                    actividad_t = time.monotonic()
                if t_ == EV_KEY and c_ == BTN_LEFT and v_ == 1:
                    boton_t = time.monotonic()
                if t_ == EV_KEY and c_ == BTN_LEFT and v_ == 1 and goofy["circo"] and \
                        (circo_t is None or time.monotonic() - circo_t > circo.get("duracion", 0)):
                    try:
                        circo = json.load(open(CIRCO_JSON))
                        circo_t = time.monotonic()
                        sonar(CIRCO, CIRCO_MANDO, "¡Circo!", nombre="circo")
                    except (OSError, ValueError) as e:
                        print("No encuentro la música de circo:", e, flush=True)
        if sensor is not None and sensor in listo:
            try:
                ds = os.read(sensor, 24 * 256)   # el juego no lo ve; lo usamos para el volante
            except BlockingIOError:
                ds = b""
            for i in range(0, len(ds) - 23, 24):
                _, _, t_, c_, v_ = struct.unpack("llHHi", ds[i:i + 24])
                if t_ == EV_ABS and c_ == 0:
                    ax = v_
                elif t_ == EV_ABS and c_ == 1:
                    ay = v_
                elif t_ == EV_ABS and c_ == 2:
                    az = v_
            mag = math.sqrt(ax * ax + ay * ay + az * az)
            if abs(mag - 8192) > 2500:   # lo levantaron o movieron
                actividad_t = movido_t = time.monotonic()
            if mag > 2.2 * 8192 and ultima_mag <= 2.2 * 8192:          # sacudida fuerte
                sacudidas = [t for t in sacudidas if time.monotonic() - t < 1.2] + [time.monotonic()]
            ultima_mag = mag
        if entrada in listo:
            datos = os.read(entrada, 24 * 64)
            if not datos:
                raise OSError("mando desconectado")
            for i in range(0, len(datos) - 23, 24):
                _, _, tipo, codigo, valor = struct.unpack("llHHi", datos[i:i + 24])
                if tipo == EV_KEY or (tipo == EV_ABS and (
                        (codigo in (ABS_X, ABS_Y, ABS_RX, ABS_RY) and abs(valor - 128) > 40) or
                        (codigo in (ABS_Z, ABS_RZ) and valor > 30) or
                        (codigo in (ABS_HAT0X, ABS_HAT0Y) and valor != 0))):
                    actividad_t = time.monotonic()
                if tipo == EV_KEY and valor == 1:
                    boton_t = time.monotonic()
                # reenviar al mando virtual
                if tipo == EV_SYN:
                    virtual.emitir(EV_SYN, codigo, valor)
                elif tipo == EV_KEY and codigo in TECLAS:
                    virtual.emitir(EV_KEY, TECLAS[codigo], valor)
                elif tipo == EV_ABS and codigo == ABS_X and p.get("volante"):
                    stick_x = sticks.convertir(codigo, valor)    # se mezcla con el volante más abajo
                elif tipo == EV_ABS and codigo in (ABS_X, ABS_Y, ABS_RX, ABS_RY):
                    virtual.emitir(EV_ABS, codigo, sticks.convertir(codigo, valor))
                elif tipo == EV_ABS and codigo in (ABS_Z, ABS_RZ, ABS_HAT0X, ABS_HAT0Y):
                    virtual.emitir(EV_ABS, codigo, valor)
                # efectos
                if tipo == EV_ABS and codigo == ABS_RZ:
                    r2 = valor
                elif tipo == EV_ABS and codigo == ABS_Z:
                    l2 = valor
                elif tipo == EV_ABS and codigo == ABS_X:
                    lx = valor
                elif tipo == EV_ABS and codigo == ABS_Y:
                    ly = valor
                elif tipo == EV_ABS and codigo == ABS_RY:
                    ry = valor
                elif tipo == EV_ABS and codigo == ABS_RX:
                    rx = valor
                elif tipo == EV_ABS and codigo == ABS_HAT0X:
                    if "direccionales" in p and valor != 0 and hat_x == 0:
                        lado = "der" if valor > 0 else "izq"
                        direccional = None if direccional == lado else lado   # pulsar otra vez = apagar
                        direccional_t = time.monotonic()
                    hat_x = valor
                if tipo == EV_KEY and codigo == BTN_PS:
                    ps_abajo = valor != 0
                    if valor == 1:
                        ps_desde, ps_color, ps_paso = time.monotonic(), None, None
                    elif valor == 0 and time.monotonic() - ps_desde < 0.3 and goofy["dormilon"] and not dormido \
                            and time.monotonic() - despertar_t > 1.0:   # (no si ese toque lo despertó)
                        dormir_ya = True                     # toque corto a PS = a dormir
                if tipo == EV_KEY and codigo in (0x136, 0x137, 0x13d, 0x13e) and valor in (0, 1):
                    if codigo == 0x136:
                        l1_abajo = bool(valor)
                    elif codigo == 0x137:
                        r1_abajo = bool(valor)
                    elif codigo == 0x13d:
                        l3_abajo = bool(valor)
                    else:
                        r3_abajo = bool(valor)
                    if valor == 1 and l3_abajo and r3_abajo and goofy["sirena"]:
                        sirena = not sirena                  # L3 + R3 = sirena on/off
                        print("Sirena", "encendida" if sirena else "apagada", flush=True)
                if tipo == EV_KEY and codigo == BOTONES["x"] and valor == 1 and ps_abajo:
                    ps_reset = True
                if tipo == EV_KEY and valor == 1 and "recarga" in p and \
                        codigo == BOTONES.get(p["recarga"].get("boton", "cuadrado")):
                    recarga_t = time.monotonic()
                if tipo == EV_KEY and valor == 1 and "deslizar" in p and \
                        codigo == BOTONES.get(p["deslizar"].get("boton", "circulo")):
                    deslizar_t = time.monotonic()
                if tipo == EV_KEY and valor == 1 and "salto" in p and \
                        codigo == BOTONES.get(p["salto"].get("boton", "x")):
                    salto_t = time.monotonic()
        ahora = time.monotonic()
        urgente = False        # enviar ya, sin esperar al siguiente turno de envío

        if ahora - ultima_revision > 0.4:
            ultima_revision = ahora
            sticks.revisar()
            personal.revisar()
            goofy = leer_goofy()
            apagado = os.path.exists(APAGADO)
            if apagado:                                  # corta también los modos divertidos en marcha
                goofy = {k: False for k in goofy}
                grito_t = habla_t = mareo_t = despertar_t = terremoto_prueba = confirmar_t = ahora - 1000
                circo_t, dormido, dormir_ya, sirena = None, False, False, False
                for nombre in ("circo", "voz", "ronquido", "despertar"):
                    callar(nombre)
            grito_on = goofy["susto"]
            if goofy["musica"]:
                musica.encender()
            else:
                musica.apagar()
            if not goofy["sirena"]:
                sirena = False
            for prueba in ("probar_67", "probar_circo", "probar_dormir", "probar_despertar", "probar_mareado",
                           "probar_sirena", "probar_terremoto"):
                ruta_p = os.path.join(CARPETA, prueba)
                if not os.path.exists(ruta_p):
                    continue
                os.remove(ruta_p)
                if apagado:
                    continue
                if prueba == "probar_67":
                    habla_t, habla_n = ahora, habla_n + 1
                    hablar()
                elif prueba == "probar_circo" and circo_t is None:
                    try:
                        circo = json.load(open(CIRCO_JSON)); circo_t = ahora
                        sonar(CIRCO, CIRCO_MANDO, "¡Circo!", nombre="circo")
                    except (OSError, ValueError) as e:
                        print("No encuentro la música de circo:", e, flush=True)
                elif prueba == "probar_dormir":
                    dormir_ya = True
                elif prueba == "probar_despertar":
                    movido_t = ahora
                elif prueba == "probar_mareado":
                    mareo_t = ahora
                elif prueba == "probar_sirena":
                    sirena = not sirena
                elif prueba == "probar_terremoto":
                    terremoto_prueba = ahora
            if os.path.exists(os.path.join(CARPETA, "probar_susto")):   # prueba: como si lo lanzaras
                os.remove(os.path.join(CARPETA, "probar_susto"))
                if not apagado:
                    grito_t = ahora
                    print("¡Uy! Me lanzaste (prueba)", flush=True)
            if perfiles.revisar():
                con_volante = bool(p.get("volante"))
                p = perfiles.perfil or {}
                if bool(p.get("volante")) != con_volante:
                    # el giro por inclinación no debe quedarse puesto: el stick vuelve a su posición real
                    stick_x, inclinacion, ultimo_x = sticks.convertir(ABS_X, lx), 0.0, None
                    virtual.emitir(EV_ABS, ABS_X, stick_x)
                    virtual.emitir(EV_SYN, 0, 0)
                disparo_t = apuntar_t = recarga_t = deslizar_t = paso_t = salto_t = None
                soltar_t = tensar_t = suelta_t = None
                direccional = None

        izq = der = 0
        cr2, cl2 = p.get("r2", {}), p.get("l2", {})

        # ---- R2 ----
        efecto_r2 = g_libre()
        latido = 0.0
        if cr2.get("tipo") == "corazon":
            efecto_r2, mi, md, latido = latir(cr2, r2, st_r2, ahora)
            izq, der = max(izq, mi), max(der, md)
        elif cr2.get("tipo") == "pulsos":
            efecto_r2, fz_ = pulsar_duro(cr2, r2, ahora)
            der = max(der, fz_); izq = max(izq, fz_ // 2)
        elif cr2.get("tipo") == "sniper_rafaga":
            # 1ª mitad: gatillo duro + UN disparo de francotirador. 2ª mitad: ráfaga que te regresa el dedo.
            mitad = cr2.get("mitad", 128)
            if sniper_listo and r2 >= cr2.get("umbral_sniper", 45):
                sniper_t = tiro_t = ahora
                sniper_listo, urgente = False, True
            elif r2 < cr2.get("umbral_soltar", 20):
                sniper_listo = True
            efecto_r2 = g_por_zonas(cr2.get("zonas", [7, 7, 7, 7, 7, 3, 3, 3, 3, 3]))   # duro al inicio
            if sniper_t is not None:
                t = ahora - sniper_t
                if t < cr2.get("golpe_sniper", 0.08):            # ¡pum! patada al dedo
                    izq = der = 255
                    efecto_r2 = g_resistencia(0, 8)
                elif t < cr2.get("golpe_sniper", 0.08) + cr2.get("eco_sniper", 0.07):
                    izq, der = 255, 180
                    efecto_r2 = g_vibra(25, amplitud=8)
                else:
                    sniper_t = None
            if r2 >= mitad:
                if rafaga_t is None:
                    rafaga_t, urgente = ahora, True
                t = ahora - rafaga_t
                cad = cr2.get("cadencia", 12)
                fase = (t * cad) % 1.0
                if fase < 0.5:                                    # cada tiro: golpe fuerte y regreso del dedo
                    izq = der = cr2.get("fuerza_rafaga", 255)
                    efecto_r2 = g_resistencia(0, 8)
                else:
                    izq = max(izq, cr2.get("fuerza_entre", 120))
                    efecto_r2 = g_vibra(cad * 2, amplitud=8)
                if fase < 0.15:
                    tiro_t = ahora
            elif r2 < mitad - 15:
                rafaga_t = None
        elif cr2.get("tipo") == "disparo":
            umbral = cr2.get("umbral", 60)
            fuerza = cr2.get("fuerza", 255)
            espera = cr2.get("espera_rafaga", 0.35)
            cadencia = cr2.get("cadencia", 11)
            if disparo_t is None and r2 >= umbral:
                disparo_t = tiro_t = ahora
                urgente = True
            elif disparo_t is not None and r2 < cr2.get("umbral_soltar", max(8, umbral // 2)):
                disparo_t = None
                if cr2.get("al_soltar"):
                    soltar_t = ahora
            efecto_r2 = g_arma(cr2.get("inicio_gatillo", 2), cr2.get("fin_gatillo", 3), cr2.get("dureza", 8))
            golpe = cr2.get("duracion_golpe", 0.13)
            eco = cr2.get("duracion_eco", 0.08)
            if disparo_t is not None:
                t = ahora - disparo_t
                if t < golpe:
                    izq = der = fuerza
                    if cr2.get("empuje"):
                        efecto_r2 = g_resistencia(0, 8)    # el gatillo te devuelve el golpe al dedo
                    else:
                        efecto_r2 = g_vibra(cr2.get("patada_hz", 40))
                elif t < golpe + eco:
                    izq = cr2.get("fuerza_eco", fuerza // 3)
                    der = cr2.get("fuerza_eco_der", 0)
                    efecto_r2 = g_vibra(cr2.get("patada_hz", 40), amplitud=cr2.get("amplitud_eco", 4))
                elif t < espera or not cr2.get("rafaga", True):
                    efecto_r2 = g_libre()
                elif cr2.get("max_tiros_rafaga") and (t - espera) * cadencia >= cr2["max_tiros_rafaga"]:
                    efecto_r2 = g_libre()                 # ráfaga corta terminada
                else:
                    if ((t - espera) * cadencia) % 1.0 < 0.55:
                        izq = der = fuerza
                    efecto_r2 = g_vibra(cadencia)
        elif cr2.get("tipo") in ("arco", "carga"):
            umbral = cr2.get("umbral", 40)
            arco = cr2["tipo"] == "arco"
            duracion = cr2.get("tiempo_tension" if arco else "tiempo_carga", 1.2)
            if tensar_t is None and r2 >= umbral:
                tensar_t = ahora
            elif tensar_t is not None and r2 < cr2.get("umbral_soltar", 25):
                nivel = min(1.0, (ahora - tensar_t) / duracion)
                tensar_t = None
                if nivel > 0.15:
                    suelta_t, suelta_nivel, urgente = ahora, nivel, True
            if tensar_t is not None:
                nivel = min(1.0, (ahora - tensar_t) / duracion)
                if arco:
                    # la cuerda se endurece y cruje
                    efecto_r2 = g_presion(max(2, round(2 + 6 * nivel)))
                    if nivel < 1.0 and (ahora * 9) % 1.0 < 0.25:
                        der = max(der, int(40 + 60 * nivel))
                    elif nivel >= 1.0 and (ahora * 3) % 1.0 < 0.1:
                        der = max(der, 90)        # tensión máxima: temblor de aguantar
                else:
                    # el arma zumba cada vez más rápido y fuerte
                    efecto_r2 = g_vibra(int(8 + 52 * nivel), amplitud=max(2, round(3 + 5 * nivel)))
                    izq = max(izq, int(30 + 90 * nivel))
                    if nivel >= 1.0 and (ahora * 6) % 1.0 < 0.3:
                        der = max(der, 160)       # carga completa: late
            if suelta_t is not None:
                t = ahora - suelta_t
                dur = (0.06 + 0.06 * suelta_nivel) if arco else (0.12 + 0.18 * suelta_nivel)
                if t < dur:
                    if arco:
                        der = max(der, 255); izq = max(izq, int(120 + 135 * suelta_nivel))
                        efecto_r2 = g_vibra(60, amplitud=8)
                    else:
                        izq = der = int(120 + 135 * suelta_nivel)
                        efecto_r2 = g_resistencia(0, 8) if t < 0.06 else g_vibra(20, amplitud=8)
                else:
                    suelta_t = None
        elif cr2.get("tipo") == "acelerador":
            if "inicial" in cr2:
                # suave al principio; tras "espera" s acelerando, empuja cada vez más el dedo
                if r2 >= cr2.get("umbral", 30):
                    if acelerar_t is None:
                        acelerar_t = ahora
                else:
                    acelerar_t = None
                nivel = cr2["inicial"]
                if acelerar_t is not None:
                    t = ahora - acelerar_t - cr2.get("espera", 5.0)
                    if t > 0:
                        avance = min(1.0, t / cr2.get("subida", 4.0))
                        nivel = round(cr2["inicial"] + (cr2.get("maxima", 8) - cr2["inicial"]) * avance)
                efecto_r2 = g_presion(max(1, min(8, nivel)))
            elif "zonas" in cr2:
                efecto_r2 = g_por_zonas(cr2["zonas"])          # suave al inicio y se endurece poco a poco
                n_reg = cr2.get("regresos_fondo", 0)
                if n_reg:
                    # al llegar al fondo: el gatillo te regresa el dedo N veces y luego queda libre
                    if fondo_t is None and r2 >= cr2.get("fondo", 245):
                        fondo_t, urgente = ahora, True
                    elif fondo_t is not None and r2 < cr2.get("rearmar", 150):
                        fondo_t = None                         # lo soltaste: listo para la próxima
                    if fondo_t is not None:
                        t = ahora - fondo_t
                        golpe, pausa = cr2.get("golpe_regreso", 0.08), cr2.get("pausa_regreso", 0.1)
                        ciclo = golpe + pausa
                        if t < n_reg * ciclo:
                            efecto_r2 = g_resistencia(0, 8) if (t % ciclo) < golpe else g_libre()
                        else:
                            efecto_r2 = g_libre()              # después: libre mientras lo mantienes
            else:
                efecto_r2 = g_presion(cr2.get("dureza", 6))
            if "motor_min" in cr2:
                # vibración que crece con lo apretado: levísima al principio, brutal al fondo
                x = r2 / 255
                # si lo mantienes apretado fuerte un rato, la vibración fuerte baja a una suave
                factor = 1.0
                if "bajar_tras" in cr2:
                    if r2 >= cr2.get("umbral_fuerte", 200):
                        if fuerte_desde is None:
                            fuerte_desde = ahora
                        t = ahora - fuerte_desde - cr2["bajar_tras"]
                        if t > 0:
                            factor = max(cr2.get("nivel_suave", 0.2), 1 - t / cr2.get("bajada", 1.0)
                                         * (1 - cr2.get("nivel_suave", 0.2)))
                    elif r2 < cr2.get("umbral_fuerte", 200) - 40:
                        fuerte_desde = None                    # lo aflojaste: vuelve la vibración normal
                if r2 > 3:
                    v = cr2["motor_min"] + (cr2.get("motor_max", 255) - cr2["motor_min"]) * x ** cr2.get("curva", 2.5)
                    if r2 >= cr2.get("fondo", 235):           # a fondo: los dos motores a tope
                        v = 255
                    v = int(v * factor)
                    izq = max(izq, v)
                    if cr2.get("ambos") or r2 >= cr2.get("fondo", 235):
                        der = max(der, v)
            else:
                izq = max(izq, int(cr2.get("motor", 90) * r2 / 255))

        # ---- efectos al soltar R2 (p. ej. corredera de la escopeta) ----
        if soltar_t is not None:
            golpes = cr2.get("al_soltar", [])
            t = ahora - soltar_t
            if not golpes or t > max(g[0] + g[1] for g in golpes):
                soltar_t = None
            else:
                for inicio, dur, mi, md in golpes:
                    if inicio <= t < inicio + dur:
                        izq, der = max(izq, mi), max(der, md)

        # ---- L2 ----
        efecto_l2 = g_libre()
        if cl2.get("tipo") == "mira":
            ini, maxi = cl2.get("inicial", 3), cl2.get("maxima", 8)
            if apuntar_t is None and l2 >= cl2.get("umbral", 40):
                apuntar_t = ahora
            elif apuntar_t is not None and l2 < cl2.get("umbral", 40) - 15:
                apuntar_t = None
            nivel = ini
            if apuntar_t is not None:
                avance = min(1.0, (ahora - apuntar_t) / cl2.get("tiempo", 3.0))
                nivel = round(ini + (maxi - ini) * avance)
            efecto_l2 = g_presion(max(1, min(8, nivel)))
        elif cl2.get("tipo") == "corazon":
            # apuntar tenso + latido de corazón (pum-pum)
            efecto_l2, mi, md, lat_ = latir(cl2, l2, st_l2, ahora)
            izq, der, latido = max(izq, mi), max(der, md), max(latido, lat_)
        elif cl2.get("tipo") == "pulsos":
            efecto_l2, fz_ = pulsar_duro(cl2, l2, ahora)
            izq = max(izq, fz_); der = max(der, fz_ // 2)
        elif cl2.get("tipo") == "freno_por_tramos":
            efecto_l2 = g_por_zonas(cl2.get("zonas", [8, 8, 7, 5, 3, 2, 2, 2, 2, 2]))
        elif cl2.get("tipo") == "freno":
            efecto_l2 = g_resistencia(cl2.get("posicion", 4), cl2.get("fuerza", 7))
            # frenada a fondo: las ruedas tiemblan (como el ABS)
            if cl2.get("abs") and l2 >= cl2.get("umbral_abs", 220):
                if (ahora * cl2.get("pulsos_abs", 14)) % 1.0 < 0.5:
                    izq, der = max(izq, cl2.get("fuerza_abs", 170)), max(der, cl2.get("fuerza_abs", 170))
                efecto_l2 = g_vibra(cl2.get("pulsos_abs", 14), amplitud=6, posicion=cl2.get("posicion", 4))

        mio = personal.de(p.get("id"))     # color elegido en la app o con PS

        # ---- elegir color: mantén PS y gira el stick derecho (X = volver al color original) ----
        eligiendo = ps_abajo and ahora - ps_desde > 0.3 and not apagado
        if eligiendo:
            dx, dy = rx - 128, ry - 128
            if math.hypot(dx, dy) > 70:
                tono = (math.atan2(-dy, dx) / (2 * math.pi)) % 1.0
                paso = int(tono * 36)
                if paso != ps_paso:
                    ps_paso = paso
                    golpe_hasta, golpe_fuerza = ahora + 0.02, 70      # tic, tic al girar la rueda
                ps_color = color_de_tono(paso / 36)
        if ps_reset:
            ps_reset = False
            ps_color = None
            if p.get("id") and p.get("id") != "apagado":
                guardar_color(p["id"], None)
                personal.revisar()
                mio = personal.de(p.get("id"))
                confirmar_t = ahora
                print("Color: vuelve al original del perfil", flush=True)
        if not ps_abajo and ps_color is not None:
            if p.get("id") and p.get("id") != "apagado":
                guardar_color(p["id"], ps_color)
                personal.revisar()
                mio = personal.de(p.get("id"))
                confirmar_t = ahora
                print("Color elegido con PS:", ps_color, flush=True)
            ps_color = None
        if ahora < golpe_hasta:
            izq, der = max(izq, golpe_fuerza), max(der, golpe_fuerza)

        # ---- recarga ----
        if recarga_t is not None:
            golpes = p.get("recarga", {}).get("golpes", [])
            t = ahora - recarga_t
            if not golpes or t > max(g[0] + g[1] for g in golpes):
                recarga_t = None
            else:
                for inicio, dur, mi, md in golpes:
                    if inicio <= t < inicio + dur:
                        izq, der = max(izq, mi), max(der, md)

        # ---- deslizarse con R2: se activa al apretarlo pasado el umbral ----
        if p.get("deslizar", {}).get("boton") == "r2":
            umbral_r2 = p["deslizar"].get("umbral", 60)
            if not r2_pulsado and r2 >= umbral_r2:
                r2_pulsado = True
                deslizar_t = ahora
            elif r2_pulsado and r2 < umbral_r2 - 25:
                r2_pulsado = False

        # ---- deslizarse: golpe al tocar el suelo + roce que se va apagando ----
        if deslizar_t is not None:
            cd = p.get("deslizar", {})
            dur, fz = cd.get("duracion", 0.7), cd.get("fuerza", 230)
            t = ahora - deslizar_t
            if t > dur:
                deslizar_t = None
            else:
                if t < 0.06:
                    izq, der = max(izq, 255), max(der, 255)
                env = (1 - t / dur) ** 1.5
                roce = 0.7 + 0.3 * math.sin(2 * math.pi * 26 * t)     # textura del suelo
                izq = max(izq, int(fz * env * roce))
                der = max(der, int(fz * 0.7 * env * (1.3 - roce)))

        # ---- salto: impulso al despegar + golpe al aterrizar ----
        en_el_aire = False
        if salto_t is not None:
            cs = p.get("salto", {})
            t = ahora - salto_t
            aterriza = cs.get("aterrizaje", 0.55)
            if t < 0.05:
                izq, der = max(izq, cs.get("despegue", 110)), max(der, cs.get("despegue", 110) + 50)
            if t < aterriza:
                en_el_aire = True
            elif t < aterriza + 0.08:
                izq, der = max(izq, cs.get("fuerza", 230)), max(der, cs.get("fuerza", 230) // 2)
            else:
                salto_t = None

        # ---- pasos al moverse con el stick izquierdo ----
        cp = p.get("pasos")
        if cp and deslizar_t is None and not en_el_aire:
            adelante = (127.5 - ly) / 127.5
            lado = (lx - 127.5) / 127.5
            m = max(0.0, adelante) if cp.get("solo_adelante", True) else math.hypot(adelante, lado)
            m = min(1.0, m)
            umbral = cp.get("umbral", 0.25)
            if m < umbral:
                paso_t = None
            else:
                avance = (m - umbral) / (1 - umbral)           # 0 = caminar, 1 = correr
                intervalo = cp.get("caminar", 0.55) + (cp.get("correr", 0.30) - cp.get("caminar", 0.55)) * avance
                fuerza = int(cp.get("fuerza", 140) * (0.6 + 0.4 * avance))
                if paso_t is None or ahora - paso_t >= intervalo:
                    paso_t = ahora
                    pie = 1 - pie
                if ahora - paso_t < cp.get("duracion_paso", 0.06):
                    if pie == 0:
                        izq = max(izq, fuerza)
                    else:
                        der = max(der, min(255, int(fuerza * 1.4)))   # el motor derecho es más suave

        # ---- susto: si el mando cae libremente (lo lanzaste), se preocupa ----
        if grito_on and sensor is not None:
            if math.sqrt(ax * ax + ay * ay + az * az) < 0.35 * 8192:
                if caida_t is None:
                    caida_t = ahora
                elif ahora - caida_t >= 0.07 and ahora - grito_t > 2.0:
                    grito_t = ahora
                    print("¡Uy! Me lanzaste", flush=True)
            else:
                caida_t = None

        # ---- direccionales: tic... tac... en el lado elegido + luz ámbar parpadeando ----
        color = list(mio.get("color") or p.get("color", [0, 100, 255]))
        color_base = list(color)
        if direccional and "direccionales" in p:
            cdir = p["direccionales"]
            periodo = cdir.get("periodo", 0.8)
            t = (ahora - direccional_t) % periodo
            fz = cdir.get("fuerza", 110)
            golpe = 0
            if t < 0.035:
                golpe = fz                      # tic (se enciende)
            elif periodo / 2 <= t < periodo / 2 + 0.03:
                golpe = int(fz * 0.6)           # tac (se apaga)
            if direccional == "izq":
                izq = max(izq, golpe)
            else:
                der = max(der, min(255, int(golpe * 1.4)))   # el motor derecho es más suave
            if t < periodo / 2:
                color = cdir.get("color", [255, 120, 0])

        # ---- volante: inclinar el mando gira el carro (stick izquierdo X) ----
        cv = p.get("volante")
        if cv:
            if math.hypot(ax, ay) > 4096:                     # mando sostenido, no tumbado en la mesa
                grados = math.degrees(math.atan2(-ax, ay))
                if cv.get("invertir"):
                    grados = -grados
            else:
                grados = 0.0
            inclinacion += (grados - inclinacion) * 0.35          # suavizado
            zm, maximo = cv.get("zona_muerta", 4), cv.get("angulo_max", 30)
            giro = 0.0
            if abs(inclinacion) > zm:
                giro = min(1.0, (abs(inclinacion) - zm) / (maximo - zm)) * (1 if inclinacion > 0 else -1)
            # si mueves el stick, manda el stick; si no, manda la inclinación
            x = stick_x if abs(stick_x) > 3000 else int(giro * 32767)
            if x != ultimo_x:
                virtual.emitir(EV_ABS, ABS_X, x)
                virtual.emitir(EV_SYN, 0, 0)
                ultimo_x = x

        leds = 0x04                                   # LED del centro (jugador 1)

        # ---- modo caza: luz que late al apuntar y destello de colores al disparar ----
        if p.get("luces_caza"):
            if (cl2.get("tipo") == "corazon" and st_l2["t"] is not None) or \
                    (cr2.get("tipo") == "corazon" and st_r2["t"] is not None):
                b = 0.25 + 0.75 * latido
                color = [int(c * b) for c in color]             # la luz late con el corazón, en su color
                leds = 0x04 if latido < 0.5 else 0x0E
            td = ahora - tiro_t
            if td < 0.6:
                if td < 0.06:
                    color, leds = [255, 255, 255], 0x1F         # fogonazo blanco
                elif td < 0.14:
                    color, leds = [min(255, c + 120) for c in color_base], 0x1F   # su color, brillante
                elif td < 0.24:
                    color, leds = list(color_base), 0x0E
                else:
                    f_ = 1 - (td - 0.24) / 0.36                 # y se apaga poco a poco
                    color, leds = [int(c * f_) for c in color_base], 0x04

        # ---- preocupado: lo lanzaste -> sobresalto, temblor nervioso y luces de preocupación ----
        td = ahora - grito_t
        if td < PREOCUPADO_SEG:
            if td < 0.25:                                         # sobresalto
                izq = der = 255
            elif (td * 9) % 1.0 < 0.45:                           # temblor nervioso que se va calmando
                fz = int(210 - 130 * (td / PREOCUPADO_SEG))
                izq, der = max(izq, fz), max(der, fz)
            # luz ámbar que late como corazón acelerado (pum-pum ... pum-pum)
            latido = (td * 2.2) % 1.0
            brillo = 1.0 if latido < 0.12 or 0.22 <= latido < 0.34 else 0.25
            color = [int(255 * brillo), int(120 * brillo), 0]
            leds = [0x11, 0x0A, 0x04, 0x0A][int(td * 8) % 4]     # "ojitos" nerviosos que van y vienen
            efecto_r2 = efecto_l2 = g_vibra(10, amplitud=3)       # gatillos temblando un poquito

        # ================= GOOFY MODES =================
        # ---- six seven: stick izq arriba + der abajo (y al revés) ----
        if goofy["sixseven"]:
            nueva = "A" if (ly < 50 and ry > 205) else "B" if (ly > 205 and ry < 50) else None
            if nueva and nueva != pose:
                poses_t = [t for t in poses_t if ahora - t < 1.5] + [ahora]
                if len(poses_t) >= 2 and ahora - habla_t > max(1.1, sonidos.get("six_seven", {}).get("duracion", 0.95)):
                    habla_t, habla_n, poses_t = ahora, habla_n + 1, []
                    hablar()
            pose = nueva
        t67 = ahora - habla_t
        d67 = sonidos.get("six_seven", {}).get("duracion", 0.95)
        if t67 < d67:
            AZUL, ROJO = [0, 60, 255], [255, 0, 0]
            primero, segundo = (AZUL, ROJO) if habla_n % 2 else (ROJO, AZUL)
            if t67 < d67 / 2:                         # "Six": izquierda
                leds = 0x03
                color = primero if t67 < d67 / 2 * 0.85 else [0, 0, 0]
                if t67 < 0.08:
                    izq = max(izq, 170)
            else:                                     # "Seven": derecha
                leds = 0x18
                color = segundo if t67 < d67 * 0.92 else [0, 0, 0]
                if t67 < d67 / 2 + 0.08:
                    der = max(der, 230)

        # ---- circo: luces de colores, LEDs que van y vienen, vibración al máximo ----
        if circo_t is not None:
            tc = ahora - circo_t
            if tc > circo.get("duracion", 0):
                circo_t = None
            else:
                PALETA = [[255, 0, 0], [255, 200, 0], [0, 80, 255], [0, 220, 60], [255, 0, 200], [255, 110, 0]]
                VAIVEN = [0x01, 0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02]
                nota = None
                for e in circo["eventos"]:
                    if e["t"] > tc:
                        break
                    if e["tipo"] == "nota":
                        nota = e
                    elif e["tipo"] in ("um", "pa") and tc - e["t"] < 0.07:
                        izq = der = 255
                efecto_r2 = efecto_l2 = g_vibra(8, amplitud=8)
                if nota is not None:
                    color = PALETA[nota["n"] % len(PALETA)]
                    leds = VAIVEN[nota["n"] % len(VAIVEN)]
                    if tc - nota["t"] < nota["d"] * 0.8:
                        izq = der = 255
                    else:
                        color = [0, 0, 0]
                else:
                    color = [255, 255, 255]

        # ---- música: vibra y cambia de color al ritmo de lo que suena en la computadora ----
        if goofy["musica"] and musica.proc is not None:
            nivel = musica.nivel
            tg = ahora - musica.golpe_t
            if tg < 0.09:                                         # golpe del bombo
                izq = der = 255
            elif nivel > 0.15:
                izq = max(izq, int(150 * nivel))                  # el resto de la música, más suave
            tono = (musica.golpes * 0.09) % 1.0                   # cada golpe gira un poco el color
            brillo = 1.0 if tg < 0.15 else 0.35 + 0.65 * nivel
            color = [int(c * brillo) for c in color_de_tono(tono)]
            leds = [0x04, 0x0E, 0x1F][min(2, int(nivel * 3))]

        # ---- terremoto: mantén L1 + R1 y vibra al máximo ----
        if (goofy["terremoto"] and l1_abajo and r1_abajo) or ahora - terremoto_prueba < 2.0:
            izq = der = 255
            efecto_r2 = efecto_l2 = g_vibra(30, amplitud=8)
            color = [255, 255, 255] if (ahora * 12) % 1.0 < 0.5 else [255, 60, 0]
            leds = 0x1F if (ahora * 12) % 1.0 < 0.5 else 0x0A

        # ---- mareado: si lo sacudes mucho, se marea (colores que giran y vaivén) ----
        if goofy["mareado"] and len(sacudidas) >= 4 and ahora - mareo_t > 4.0:
            mareo_t, sacudidas = ahora, []
            print("Mareado @_@", flush=True)
        tm = ahora - mareo_t
        if tm < 3.5:
            calma = 1 - tm / 3.5
            vaiven = math.sin(2 * math.pi * (1.8 - 0.8 * tm / 3.5) * tm)
            fz = int(220 * calma)
            if vaiven > 0:
                izq = max(izq, int(fz * vaiven))
            else:
                der = max(der, int(fz * -vaiven))
            color = color_de_tono(tm * 1.3)
            leds = [0x01, 0x02, 0x04, 0x08, 0x10, 0x08, 0x04, 0x02][int(tm * 10) % 8]

        # ---- sirena: rojo y azul alternando (L3 + R3) ----
        if sirena:
            fase_s = (ahora * 2.5) % 1.0
            rojo = fase_s < 0.5
            parpadeo = (ahora * 16) % 1.0 < 0.6
            color = ([255, 0, 0] if rojo else [0, 40, 255]) if parpadeo else [0, 0, 0]
            leds = 0x03 if rojo else 0x18

        # ---- mando dormilón: toque corto a PS = se duerme y ronca; levántalo y se despierta ----
        # sin sensor de movimiento no se nota si lo levantas: despierta con un botón o pasado un rato
        sin_sensor = sensor is None and (boton_t > dormido_desde + 1.0 or ahora - dormido_desde > DORMIR_MAX)
        if dormido and (movido_t > dormido_desde + 1.5 or sin_sensor):
            dormido = False
            despertar_t = ahora
            callar("ronquido")
            sonar(os.path.join(CARPETA, "despierto.wav"), os.path.join(CARPETA, "despierto_mando.wav"), "¡Despierto!",
                  nombre="despertar")
        elif dormir_ya and not dormido:
            dormido, dormido_desde, ronquido_t = True, ahora, ahora - 100
            print("Zzz... el mando se durmió", flush=True)
        dormir_ya = False
        if dormido:
            ronq = sonidos.get("ronquido", {})
            if ahora - ronquido_t >= ronq.get("duracion", 3.0) + 0.6:
                ronquido_t = ahora
                sonar(os.path.join(CARPETA, "ronquido.wav"), os.path.join(CARPETA, "ronquido_mando.wav"), "Zzz",
                      nombre="ronquido")
            resp = 0.15 + 0.85 * (0.5 + 0.5 * math.sin(2 * math.pi * 0.25 * (ahora - dormido_desde)))
            color = [0, int(25 * resp), int(110 * resp)]
            nivel = nivel_en(ronq, ahora - ronquido_t) if ronq else 0.5 + 0.5 * math.sin(ahora * 2)
            leds = (1 << min(5, round(5 * nivel))) - 1
            if nivel > 0.2 and ((ahora - ronquido_t) * 7) % 1.0 < 0.5:
                izq = max(izq, int(130 * nivel))
            efecto_r2 = efecto_l2 = g_libre()
        elif ahora - despertar_t < sonidos.get("despertar", {}).get("duracion", 5.0):
            td = ahora - despertar_t
            LOCOS = [[255, 255, 255], [255, 0, 0], [255, 220, 0], [0, 80, 255], [255, 0, 200], [0, 255, 80]]
            color = LOCOS[int(td * 16) % len(LOCOS)]
            leds = [0x1F, 0x00, 0x15, 0x0A][int(td * 16) % 4]
            if td < 0.4 or (td * 6) % 1.0 < 0.6:
                izq = der = 255
            efecto_r2 = efecto_l2 = g_vibra(12, amplitud=8)

        # mostrando la rueda de color (PS mantenido) y confirmación al guardar
        if eligiendo:
            color = ps_color or color_base
            leds = 0x1F if (ahora * 3) % 1.0 < 0.5 else 0x0E        # LEDs avisan: estás eligiendo color
            efecto_r2 = efecto_l2 = g_libre()
        elif ahora - confirmar_t < 0.5:
            td = ahora - confirmar_t
            leds = 0x1F
            if td < 0.08 or 0.18 <= td < 0.26:                      # doble pulso: ¡guardado!
                izq = der = 150
            color = color if (td * 8) % 1.0 < 0.6 else [0, 0, 0]

        if urgente or ahora - ultimo_envio >= 0.015:
            mando.enviar(izq, der, efecto_r2, efecto_l2, color, leds=leds)
            ultimo_envio = ahora

def aviso_permisos(e):
    """Mensaje claro si el fallo es de permisos sobre el mando (o falta uinput); None si es otra cosa."""
    ruta = str(e.filename or "")
    if ruta == "/dev/uinput" and e.errno in (errno.ENOENT, errno.ENODEV):
        return "No existe /dev/uinput: falta cargar el módulo uinput (sudo modprobe uinput)."
    if isinstance(e, PermissionError) and ruta.startswith("/dev/"):
        return (f"Sin permiso para abrir {ruta}. Faltan las reglas udev: vuelve a ejecutar instalar.sh, "
                "acepta instalarlas y desconecta y conecta el mando.")
    return None

def main():
    import signal
    signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    signal.signal(signal.SIGCHLD, signal.SIG_IGN)   # los gritos terminados no dejan procesos zombi
    perfiles = Perfiles()
    perfiles.revisar()
    sticks = Sticks()
    avisado = False
    permiso_avisado = None     # para no repetir el mismo aviso en cada intento
    while True:
        hid = buscar_hidraw()
        nombre = nombre_mando(hid) if hid else None
        ev = buscar_evento(nombre) if hid else None
        if not hid or not ev:
            if not avisado:
                print("Esperando al mando...", flush=True); avisado = True
            time.sleep(2)
            continue
        avisado = False
        espera = 0
        mando = virtual = None
        entrada = sensor = touchpad = None
        try:
            mando = Mando(hid)
            global MANDO_USB
            MANDO_USB = mando.usb
            if not mando.usb and glob.glob("/sys/bus/usb/devices/*/idProduct") and any(
                    open(p).read().strip() in ("0ce6", "0df2") for p in glob.glob("/sys/bus/usb/devices/*/idProduct")):
                print("Aviso: el cable está puesto pero el mando va por Bluetooth (estado mixto): "
                      "el sonido saldrá por las bocinas", flush=True)
            original = os.path.exists(MODO_ORIGINAL)
            entrada = os.open(ev, os.O_RDONLY | os.O_NONBLOCK)
            if original:
                virtual = SinVirtual()                  # solo escuchamos; el juego usa el mando real
            else:
                fcntl.ioctl(entrada, EVIOCGRAB, 1)      # el mando real solo nos habla a nosotros
                virtual = Virtual()
            sensor = None
            ruta_sensor = buscar_evento(nombre + " Motion Sensors")
            if ruta_sensor:
                try:
                    sensor = os.open(ruta_sensor, os.O_RDONLY | os.O_NONBLOCK)
                    if not original:
                        fcntl.ioctl(sensor, EVIOCGRAB, 1)   # el juego deja de recibir la inclinación
                except OSError as e:
                    print("No pude abrir el sensor de movimiento:", e, flush=True)
                    sensor = None
            touchpad = None
            ruta_tp = buscar_evento(nombre + " Touchpad")
            if ruta_tp:
                try:
                    touchpad = os.open(ruta_tp, os.O_RDONLY | os.O_NONBLOCK)   # solo escuchar, sin bloquear
                except OSError as e:
                    print("No pude abrir el touchpad:", e, flush=True)
            modo = "modo original (sin mando virtual)" if original else "mando virtual creado"
            print(f"Mando conectado por {'cable USB' if mando.usb else 'Bluetooth'}: {ev} + {hid} -> {modo}", flush=True)
            permiso_avisado = None
            jugar(mando, entrada, perfiles, virtual, sticks, sensor, touchpad)
        except KeyboardInterrupt:
            return
        except OSError as e:
            aviso = aviso_permisos(e)
            if aviso:
                espera = 10
                if aviso != permiso_avisado:
                    permiso_avisado = aviso
                    print(aviso, "Reintento cada 10 segundos.", flush=True)
            else:
                espera = 1
                print("Conexión perdida:", e, flush=True)
        except Exception:
            espera = 3
            print("Error inesperado; reinicio los efectos en 3 segundos:", flush=True)
            traceback.print_exc()
        finally:
            if mando:      # pase lo que pase, sin vibración y con los gatillos libres
                try: mando.enviar(0, 0, g_libre(), g_libre(), [0, 100, 255], forzar=True)
                except OSError: pass
            if virtual:
                virtual.cerrar()
            for f_ in (entrada, sensor, touchpad):
                if f_ is not None:
                    try: os.close(f_)
                    except OSError: pass
            if mando:
                mando.cerrar()
            perfiles.firma = None   # al reconectar, vuelve a aplicar el perfil
        time.sleep(espera)         # ya con todo cerrado y el mando en reposo

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:      # detenido mientras esperaba al mando
        pass
    finally:
        MUSICA.apagar()
