#!/usr/bin/env python3
"""MADCO DualSense: el control en vivo, perfiles, gatillos, luz, modos y ajustes."""
import glob, json, os, struct, subprocess, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dibujo_mando as dm

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Graphene, Gsk, Gtk, Pango
try:
    gi.require_version("GLibUnix", "2.0")
    from gi.repository import GLibUnix
    fd_add = GLibUnix.fd_add_full
except (ImportError, ValueError):
    fd_add = GLib.unix_fd_add_full

CARPETA = os.path.dirname(os.path.abspath(__file__))
def _ruta(nombre):
    return os.path.join(CARPETA, nombre)

PERFILES, ACTIVO = _ruta("perfiles.json"), _ruta("perfil_activo.txt")
STICKS, GOOFY, PERSONALIZADO = _ruta("sticks.json"), _ruta("goofy.json"), _ruta("personalizado.json")
EFECTOS, EFECTO_ACTIVO = _ruta("efectos.json"), _ruta("efecto_activo.txt")
EFECTOS_L2, EFECTO_L2_ACTIVO = _ruta("efectos_l2.json"), _ruta("efecto_l2_activo.txt")
APAGADO, GRITO_APAGADO = _ruta("efectos_apagados"), _ruta("grito_apagado")
APARIENCIA = _ruta("apariencia.json")          # solo de la ventana: el tema

def _nombre_servicio():
    try:
        return open(_ruta("servicio.txt")).read().strip() or "dualsense-control.service"
    except OSError:
        return "dualsense-control.service"
SERVICIO = _nombre_servicio()

# (clave, nombre, cómo se usa, archivo de prueba)
MODOS = [
    ("musica", "Al ritmo de la música", "Vibra con los graves y cambia de color con lo que suene en la computadora.", None),
    ("susto", "Sobresalto", "Si el control va por el aire, tiembla y la luz se pone ámbar.", "probar_susto"),
    ("dormilon", "Dormilón", "Toca el botón PS para dormirlo. Despierta cuando lo levantas.", "probar_dormir"),
    ("circo", "Circo", "Haz clic en el touchpad: música, luces de colores y vibración.", "probar_circo"),
    ("terremoto", "Terremoto", "Mantén L1 y R1: vibración máxima y luces de alarma.", "probar_terremoto"),
    ("mareado", "Mareado", "Agítalo varias veces y los colores empiezan a dar vueltas.", "probar_mareado"),
    ("sirena", "Sirena", "Hunde los dos sticks a la vez: rojo y azul alternando.", "probar_sirena"),
    ("sixseven", "Six seven", "Sube un stick y baja el otro, varias veces.", "probar_67"),
]
COLORES = [("Azul", (0, 100, 255)), ("Turquesa", (0, 220, 200)), ("Verde", (0, 255, 60)), ("Amarillo", (255, 200, 0)),
           ("Naranja", (255, 90, 0)), ("Rojo", (255, 0, 0)), ("Rosa", (255, 0, 180)), ("Violeta", (120, 0, 255)),
           ("Blanco", (255, 255, 255))]
SECCIONES = [("perfiles", "Perfiles"), ("gatillos", "Gatillos"), ("luz", "Luz"),
             ("modos", "Modos"), ("ajustes", "Ajustes")]

EV_KEY, EV_ABS = 1, 3
CODIGO_PARTE = {0x130: "x", 0x131: "circulo", 0x133: "triangulo", 0x134: "cuadrado", 0x136: "l1",
                0x137: "r1", 0x13a: "crear", 0x13b: "opciones", 0x13c: "ps", 0x13d: "l3", 0x13e: "r3"}

# Medidas y colores tomados de una página de configuración de autos: cajas de 4 px, azul #3e6ae1, texto #171a20
CSS = """
@define-color fondo %(fondo)s; @define-color panel %(panel)s; @define-color caja %(caja)s;
@define-color tinta %(tinta)s; @define-color suave %(suave)s; @define-color linea %(linea)s;
@define-color marco %(marco)s; @define-color gris %(gris)s; @define-color azul #3e6ae1;
window.ds, window.ds .fondo { background: @fondo; color: @tinta; }
window.ds { font-family: "Universal Sans Text", "Inter", "Adwaita Sans", "Cantarell", sans-serif; font-size: 14px; }
.ds headerbar { background: @fondo; box-shadow: none; border: none; min-height: 56px; padding: 0 12px 0 22px; }
.ds .marca { font-weight: 700; font-size: 13px; letter-spacing: 3px; }
.ds button { box-shadow: none; outline-offset: 2px; }
.ds button.nav { background: none; color: @tinta; font-weight: 500; font-size: 14px; border-radius: 4px;
  min-height: 32px; padding: 0 14px; transition: background 330ms cubic-bezier(.5,0,0,.75); }
.ds button.nav:hover { background: alpha(@tinta, .06); }
.ds button.nav.activa { background: alpha(@tinta, .08); }
.ds .titulo { font-size: 36px; font-weight: 600; letter-spacing: -0.4px; }
.ds .subtitulo { font-size: 14px; color: @suave; }
.ds .seccion { background: @panel; border-radius: 8px; padding: 20px; }
.ds .cabeza { font-size: 21px; font-weight: 600; }
.ds .dato { font-size: 20px; font-weight: 600; }
.ds .unidad { font-size: 12px; font-weight: 500; }
.ds .nombre { font-weight: 600; font-size: 14px; }
.ds flowboxchild { padding: 0; min-width: 0; }
.ds .nota { font-size: 12px; font-weight: 400; color: @suave; }
.ds button.opcion { background: transparent; color: @tinta; border-radius: 4px; padding: 14px 16px; min-height: 40px;
  box-shadow: inset 0 0 0 1px @marco; transition: box-shadow 250ms, background 250ms; }
.ds button.opcion:hover { box-shadow: inset 0 0 0 1px @tinta; }
.ds button.opcion.elegida { background: @caja; box-shadow: inset 0 0 0 2px @tinta; }
.ds button.pestana { background: none; border-radius: 0; color: @suave; font-weight: 500; min-height: 40px;
  box-shadow: inset 0 -1px 0 0 @linea; }
.ds button.pestana.activa { color: @tinta; box-shadow: inset 0 -2px 0 0 @tinta; }
.ds button.azul, .ds button.claro { border-radius: 4px; min-height: 40px; padding: 0 24px; font-weight: 500; font-size: 14px;
  transition: background 330ms; }
.ds button.azul { background: @azul; color: white; }
.ds button.azul:hover { background: #3457b1; }
.ds button.claro { background: @gris; color: @tinta; }
.ds button.claro:hover { background: alpha(@tinta, .13); }
.ds button.chico { min-height: 32px; padding: 0 16px; font-size: 13px; }
.ds button.llamada { background: none; color: @suave; font-weight: 600; font-size: 13px; padding: 2px 4px; min-height: 26px; border-radius: 4px; }
.ds button.llamada:hover, .ds button.llamada.activa { color: @tinta; }
.ds .mas { background: @gris; color: @tinta; border-radius: 4px; min-width: 20px; min-height: 20px; font-weight: 600; }
.ds button.flecha { background: @gris; color: @tinta; border-radius: 4px; min-width: 38px; min-height: 38px; padding: 0; }
.ds button.flecha:hover { background: alpha(@tinta, .13); }
.ds .puntos { background: @gris; border-radius: 4px; padding: 0 12px; min-height: 38px; }
.ds button.punto { background: none; padding: 0 5px; min-width: 10px; min-height: 38px; }
.ds button.punto > box { background: alpha(@tinta, .24); border-radius: 99px; min-width: 10px; min-height: 10px; }
.ds button.punto.activa > box { background: @tinta; }
.ds button.muestra { background: none; padding: 5px; border-radius: 99px; min-width: 28px; min-height: 28px; }
.ds button.muestra:hover { box-shadow: inset 0 0 0 1px @marco; }
.ds button.muestra.elegida { box-shadow: inset 0 0 0 2px @tinta; }
.ds .barra { background: @fondo; border-top: 1px solid @linea; box-shadow: 0 -4px 14px alpha(black, .05); padding: 14px 24px; }
.ds switch { border-radius: 99px; background: alpha(@tinta, .20); min-height: 24px; }
.ds switch:checked { background: @azul; }
.ds scale trough { background: alpha(@tinta, .16); min-height: 4px; }
.ds scale highlight { background: @azul; min-height: 4px; }
.ds scrolledwindow { background: transparent; }
"""
CLARO = dict(fondo="#ffffff", panel="#f7f7f7", caja="#ffffff", tinta="#171a20", suave="#5c5e62", linea="#d0d1d2",
             marco="rgba(92,94,98,.7)", gris="#f4f4f4")
OSCURO = dict(fondo="#000000", panel="#121314", caja="#1c1e21", tinta="#ffffff", suave="#a2a3a5", linea="#2b2d30",
              marco="rgba(162,163,165,.45)", gris="#1c1e21")


# ---------------- datos ----------------
def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            datos = json.load(f)
    except (OSError, ValueError):
        return defecto
    return datos if isinstance(datos, type(defecto)) else defecto

def guardar_json(ruta, datos):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    os.replace(tmp, ruta)

def leer_texto(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return f.read().strip() or defecto
    except OSError:
        return defecto

def escribir_texto(ruta, texto):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto + "\n")

def bateria():
    for d in glob.glob("/sys/class/power_supply/ps-controller-battery-*"):
        try:
            return int(leer_texto(d + "/capacity", "")), leer_texto(d + "/status", "")
        except ValueError:
            pass
    return None, None

def conexion():
    """'USB', 'Bluetooth' o None, según el bus con el que el sistema ve el control."""
    for ev in glob.glob("/sys/class/input/event*/device"):
        nombre = leer_texto(ev + "/name", "")
        if "DualSense" in nombre and not any(p in nombre for p in ("Motion", "Touchpad", "Headset")):
            return "USB" if leer_texto(ev + "/id/bustype", "") == "0003" else "Bluetooth"
    return None

def servicio_activo():
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", SERVICIO], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.stdout.strip() == "active"

def arrancar_servicio():
    if not servicio_activo():
        subprocess.run(["systemctl", "--user", "start", SERVICIO])

def perfil_activo():
    return leer_texto(ACTIVO, "normal")


# ---------------- lectura en vivo del control ----------------
class LectorMando:
    """Escucha el control real (sin tocarlo) para mover el dibujo."""
    def __init__(self, al_cambiar):
        self.al_cambiar = al_cambiar
        self.pulsados, self.l2, self.r2 = set(), 0, 0
        self.sticks = [128, 128, 128, 128]
        self.fds = {}
        GLib.timeout_add_seconds(2, self.conectar)
        self.conectar()

    def conectar(self):
        for ev in glob.glob("/sys/class/input/event*"):
            nombre = leer_texto(ev + "/device/name", "")
            if "DualSense" not in nombre or "Motion" in nombre or "Headset" in nombre:
                continue
            tipo = "touchpad" if "Touchpad" in nombre else "mando"
            if tipo in self.fds:
                continue
            try:
                fd = os.open("/dev/input/" + os.path.basename(ev), os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self.fds[tipo] = fd
            fd_add(GLib.PRIORITY_DEFAULT, fd, GLib.IOCondition.IN | GLib.IOCondition.HUP | GLib.IOCondition.ERR,
                   self.leer, tipo)
        return True

    def leer(self, fd, condicion, tipo):
        try:
            datos = os.read(fd, 24 * 64)
        except BlockingIOError:
            return True
        except OSError:
            datos = b""
        if not datos:
            os.close(fd)
            self.fds.pop(tipo, None)
            self.pulsados.clear()
            self.l2 = self.r2 = 0
            self.sticks = [128, 128, 128, 128]
            self.al_cambiar()
            return False
        antes = (set(self.pulsados), self.l2, self.r2, list(self.sticks))
        for i in range(0, len(datos) - 23, 24):
            _, _, t, c, v = struct.unpack("llHHi", datos[i:i + 24])
            if t == EV_KEY:
                parte = ("touchpad" if c == 0x110 else None) if tipo == "touchpad" else CODIGO_PARTE.get(c)
                if parte:
                    (self.pulsados.add if v else self.pulsados.discard)(parte)
            elif t == EV_ABS and tipo == "mando":
                if c == 2:
                    self.l2 = v
                elif c == 5:
                    self.r2 = v
                elif c in (0, 1, 3, 4):
                    self.sticks[{0: 0, 1: 1, 3: 2, 4: 3}[c]] = v
                elif c in (16, 17):
                    menos, mas = ("izquierda", "derecha") if c == 16 else ("arriba", "abajo")
                    self.pulsados -= {menos, mas}
                    if v:
                        self.pulsados.add(mas if v > 0 else menos)
        if antes != (self.pulsados, self.l2, self.r2, self.sticks):
            self.al_cambiar()
        return True


# ---------------- escenario: el control y sus etiquetas ----------------
def _textura(capa):
    s = capa.sup
    capa.textura = Gdk.MemoryTexture.new(s.get_width(), s.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
                                         GLib.Bytes.new(bytes(s.get_data())), s.get_stride())
    capa.sup = None
    return capa


class Escenario(Gtk.Widget):
    """Dibuja las capas con la tarjeta gráfica y coloca las etiquetas con su línea."""
    # sección, texto, punto del dibujo que señala, dónde va la etiqueta (coordenadas del dibujo)
    LLAMADAS = [("gatillos", "Gatillos", (240, 14), (240, -72)), ("luz", "Barra de luz", (669, 100), (669, -72)),
                ("ajustes", "Sticks", (347, 456), (347, 560)), ("modos", "Modos", (653, 456), (653, 560))]

    def __init__(self, estado, al_llamar):
        super().__init__(hexpand=True, vexpand=True)
        self.estado, self.mando = estado, dm.Mando(_textura)
        self.set_size_request(380, 300)
        self.set_overflow(Gtk.Overflow.HIDDEN)
        self.niveles, self.reloj = {}, None         # cuánto está hundida cada pieza (0 a 1)
        self.etiquetas = {}
        for clave, texto, _, _ in self.LLAMADAS:
            caja = Gtk.Box(spacing=8)
            caja.append(Gtk.Label(label=texto))
            caja.append(Gtk.Label(label="+", css_classes=["mas"], valign=Gtk.Align.CENTER))
            b = Gtk.Button(child=caja, css_classes=["llamada"])
            b.connect("clicked", lambda _b, k=clave: al_llamar(k))
            b.set_parent(self)
            self.etiquetas[clave] = b

    def medidas(self):
        ancho, alto = self.get_width(), self.get_height()
        s = max(0.05, min((ancho - 32) / dm.ANCHO, (alto - 16) / (dm.ALTO + 110)))
        return s, (ancho - dm.ANCHO * s) / 2, (alto - (dm.ALTO + 110) * s) / 2 + 100 * s

    def mover(self):
        """Algo cambió en el control: anima hasta alcanzar el nuevo estado."""
        self.queue_draw()
        if self.reloj is None:
            self.antes = None
            self.reloj = self.add_tick_callback(self.avanzar)

    def avanzar(self, _w, reloj):
        ahora = reloj.get_frame_time() / 1e6
        dt, self.antes = min(0.05, ahora - self.antes) if self.antes else 1 / 60, ahora
        pulsados, falta = self.estado().get("pulsados", ()), False
        for n in set(self.niveles) | set(pulsados):
            meta, v = float(n in pulsados), self.niveles.get(n, 0.0)
            v += (meta - v) * min(1, dt * (26 if meta else 14))
            if abs(meta - v) < 0.01:
                v = meta
            else:
                falta = True
            self.niveles[n] = v
        self.queue_draw()
        if falta:
            return GLib.SOURCE_CONTINUE
        self.reloj = None
        return GLib.SOURCE_REMOVE

    def do_measure(self, orientacion, para):
        for b in self.etiquetas.values():
            b.measure(orientacion, -1)
        return 0, 0, -1, -1

    def do_size_allocate(self, ancho, alto, linea):
        s, ox, oy = self.medidas()
        for clave, _, _, (x, y) in self.LLAMADAS:
            b = self.etiquetas[clave]
            w = b.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            h = b.measure(Gtk.Orientation.VERTICAL, w)[1]
            r = Gdk.Rectangle()
            r.x, r.y, r.width, r.height = int(ox + x * s + 4), int(oy + y * s), w, h
            r.x = max(0, min(r.x, ancho - w)); r.y = max(0, r.y)
            b.size_allocate(r, -1)

    def do_snapshot(self, snap):
        s, ox, oy = self.medidas()
        def rect(x, y, w, h):
            return Graphene.Rect().init(ox + x * s, oy + y * s, w * s, h * s)
        for capa, dx, dy, e, alfa in self.mando.capas({**self.estado(), "niveles": self.niveles}):
            if alfa < 1:
                snap.push_opacity(alfa)
            snap.append_scaled_texture(capa.textura, Gsk.ScalingFilter.TRILINEAR,
                                       rect(capa.x + dx + capa.w * (1 - e) / 2, capa.y + dy + capa.h * (1 - e) / 2,
                                            capa.w * e, capa.h * e))
            if alfa < 1:
                snap.pop()
        linea = Gdk.RGBA(); linea.parse("rgba(128,130,135,.55)")
        for clave, _, (px, py), (_, y) in self.LLAMADAS:
            y0, y1 = sorted((py, y if y < py else y + 34 / s))
            snap.append_color(linea, Graphene.Rect().init(round(ox + px * s), oy + y0 * s, 1, (y1 - y0) * s))
        for b in self.etiquetas.values():
            self.snapshot_child(b, snap)

    def do_dispose(self):
        for b in self.etiquetas.values():
            if b.get_parent():
                b.unparent()
        self.etiquetas = {}


class Muestra(Gtk.Widget):
    """Círculo de color para elegir."""
    def __init__(self, rgb):
        super().__init__(valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.set_size_request(28, 28)
        self.poner(rgb)

    def poner(self, rgb):
        import cairo
        sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, 84, 84)
        cr = cairo.Context(sup); cr.scale(3, 3)
        cr.arc(14, 14, 13, 0, dm.DOS_PI)
        cr.set_source_rgb(*rgb); cr.fill_preserve()
        cr.set_source_rgba(0.35, 0.36, 0.38, 0.45); cr.set_line_width(1); cr.stroke()
        sup.flush()
        self.textura = Gdk.MemoryTexture.new(84, 84, Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED,
                                             GLib.Bytes.new(bytes(sup.get_data())), sup.get_stride())
        self.queue_draw()

    def do_snapshot(self, snap):
        snap.append_texture(self.textura, Graphene.Rect().init(0, 0, self.get_width(), self.get_height()))


# ---------------- ventana ----------------
def etiqueta(texto, clase="", **kw):
    kw.setdefault("xalign", 0)
    return Gtk.Label(label=texto, css_classes=clase.split(), **kw)

def boton(texto, clase, accion, **kw):
    b = Gtk.Button(label=texto, css_classes=clase.split(), **kw)
    b.connect("clicked", lambda _b: accion())
    return b

def marcar(widget, clase, si):
    (widget.add_css_class if si else widget.remove_css_class)(clase)

def corta(texto):
    """Primera frase de una descripción larga."""
    fin = texto.find(". ")
    return texto if fin < 0 else texto[:fin + 1]


class Ventana(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="MADCO DualSense", css_classes=["ds"])
        self.set_default_size(1240, 760)
        self.set_size_request(860, 560)
        self.pers = leer_json(PERSONALIZADO, {})
        self.perfiles = leer_json(PERFILES, [])
        self.efectos = {"r2": leer_json(EFECTOS, []), "l2": leer_json(EFECTOS_L2, [])}
        self.apariencia = {"tema": "claro", **leer_json(APARIENCIA, {})}
        self.sticks = {"der_horizontal": 1.0, "der_vertical": 1.0, "izq_horizontal": 1.0, "izq_vertical": 1.0,
                       "zona_muerta": 0.06, **leer_json(STICKS, {})}
        self.guardados = {}
        self.cambiando = False
        self.lector = None
        self.gatillo = "r2"
        self.firma = None

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), self.css,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.gestor = Adw.StyleManager.get_default()
        self.gestor.connect("notify::dark", lambda *_: self.pintar_tema())
        self.poner_tema(self.apariencia["tema"], guardar=False)

        vista = Adw.ToolbarView()
        vista.add_top_bar(self.cabecera())
        centro = Gtk.Box(css_classes=["fondo"])
        centro.append(self.escena())
        centro.append(self.panel())
        vista.set_content(centro)
        vista.add_bottom_bar(self.barra())
        self.tostadas = Adw.ToastOverlay(child=vista)
        self.set_content(self.tostadas)

        self.ir("perfiles")
        self.lector = LectorMando(self.escenario.mover)
        self.actualizar()
        reloj = GLib.timeout_add_seconds(3, self.actualizar)
        self.connect("close-request", self.al_cerrar, reloj)

    def al_cerrar(self, _v, reloj):
        GLib.source_remove(reloj)
        for ident, funcion in list(self.guardados.values()):      # lo que aún no se había escrito
            GLib.source_remove(ident)
            funcion()
        self.guardados.clear()
        return False

    # ======== estructura ========
    def cabecera(self):
        cab = Adw.HeaderBar()
        cab.pack_start(etiqueta("MADCO DUALSENSE", "marca"))
        nav = Gtk.Box(spacing=2, valign=Gtk.Align.CENTER)
        self.navegacion = {}
        for clave, texto in SECCIONES:
            b = boton(texto, "nav", lambda k=clave: self.ir(k))
            nav.append(b)
            self.navegacion[clave] = b
        cab.set_title_widget(nav)
        return cab

    def escena(self):
        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True, margin_bottom=18, margin_start=12)
        self.escenario = Escenario(self.estado_dibujo, self.ir)
        caja.append(self.escenario)
        pie = Gtk.Box(spacing=12, halign=Gtk.Align.CENTER)
        def flecha(icono, paso, nombre):
            b = Gtk.Button(icon_name=icono, css_classes=["flecha"], tooltip_text=nombre)
            b.connect("clicked", lambda _b: self.saltar(paso))
            return b
        pie.append(flecha("go-previous-symbolic", -1, "Perfil anterior"))
        puntos = Gtk.Box(css_classes=["puntos"])
        self.puntos = {}
        for p in self.perfiles:
            b = Gtk.Button(child=Gtk.Box(valign=Gtk.Align.CENTER), css_classes=["punto"], tooltip_text=p["nombre"])
            b.connect("clicked", lambda _b, i=p["id"]: self.poner_perfil(i))
            puntos.append(b)
            self.puntos[p["id"]] = b
        pie.append(puntos)
        pie.append(flecha("go-next-symbolic", 1, "Perfil siguiente"))
        caja.append(pie)
        return caja

    def panel(self):
        self.pilas = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=220, vhomogeneous=False)
        for clave, _ in SECCIONES:
            hoja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin_top=8, margin_bottom=28,
                           margin_start=12, margin_end=24)
            getattr(self, "hoja_" + clave)(hoja)
            rueda = Gtk.ScrolledWindow(child=hoja, hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
            self.pilas.add_named(rueda, clave)
        self.pilas.set_size_request(436, -1)
        self.pilas.set_hexpand(False)
        return self.pilas

    def barra(self):
        fila = Gtk.Box(spacing=28, css_classes=["barra"])
        izq = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, hexpand=True, valign=Gtk.Align.CENTER)
        self.b_perfil = etiqueta("", "dato", ellipsize=Pango.EllipsizeMode.END)
        self.b_resumen = etiqueta("", "nota", ellipsize=Pango.EllipsizeMode.END)
        izq.append(self.b_perfil); izq.append(self.b_resumen)
        fila.append(izq)
        bat = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1, valign=Gtk.Align.CENTER)
        self.b_bateria, self.b_estado = etiqueta("", "dato"), etiqueta("", "nota")
        bat.append(self.b_bateria); bat.append(self.b_estado)
        fila.append(bat)
        self.b_efectos = boton("", "azul", self.alternar_efectos, valign=Gtk.Align.CENTER)
        self.b_efectos.set_size_request(170, -1)
        fila.append(self.b_efectos)
        return fila

    def ir(self, clave):
        self.pilas.set_visible_child_name(clave)
        for k, b in self.navegacion.items():
            marcar(b, "activa", k == clave)
        for k, b in self.escenario.etiquetas.items():
            marcar(b, "activa", k == clave)

    # ======== piezas del panel ========
    def titulo(self, hoja, texto, sub):
        hoja.append(etiqueta(texto, "titulo", xalign=0.5, margin_top=10))
        hoja.append(etiqueta(sub, "subtitulo", xalign=0.5, wrap=True, justify=Gtk.Justification.CENTER, margin_bottom=10,
                             max_width_chars=44))

    def seccion(self, hoja, titulo=None, nota=None):
        s = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, css_classes=["seccion"])
        if titulo:
            s.append(etiqueta(titulo, "cabeza"))
        if nota:
            s.append(etiqueta(nota, "nota", wrap=True, max_width_chars=48))
        hoja.append(s)
        return s

    def opcion(self, caja, nombre, descripcion, accion):
        """Caja que se elige: nombre y una frase; la elegida muestra la explicación completa."""
        dentro = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        dentro.append(etiqueta(nombre, "nombre", wrap=True))
        nota = etiqueta(corta(descripcion), "nota", wrap=True, max_width_chars=44, visible=bool(descripcion))
        dentro.append(nota)
        b = Gtk.Button(child=dentro, css_classes=["opcion"])
        b.connect("clicked", lambda _b: accion())
        def elegir(si):
            marcar(b, "elegida", si)
            nota.set_label(descripcion if si else corta(descripcion))
            nota.set_lines(-1 if si else 2)
            nota.set_ellipsize(Pango.EllipsizeMode.NONE if si else Pango.EllipsizeMode.END)
        b.elegir = elegir
        caja.append(b)
        return b

    def fila(self, caja, nombre, nota, *controles):
        f = Gtk.Box(spacing=12)
        textos = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        textos.append(etiqueta(nombre, "nombre"))
        if nota:
            textos.append(etiqueta(nota, "nota", wrap=True, max_width_chars=30))
        f.append(textos)
        for c in controles:
            c.set_valign(Gtk.Align.CENTER)
            f.append(c)
        caja.append(f)
        return f

    # ======== Perfiles ========
    def hoja_perfiles(self, hoja):
        self.titulo(hoja, "Perfiles", "Elige a qué vas a jugar. Los gatillos, la vibración y la luz cambian al instante.")
        s = self.seccion(hoja)
        datos = Gtk.Box(homogeneous=True, margin_bottom=6)
        self.datos = {}
        for clave, texto in (("bateria", "Batería"), ("conexion", "Conexión"), ("efectos", "Efectos")):
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            self.datos[clave] = etiqueta("", "dato")
            c.append(self.datos[clave]); c.append(etiqueta(texto, "nota"))
            datos.append(c)
        s.append(datos)
        self.op_perfiles = {p["id"]: self.opcion(s, p["nombre"], p.get("descripcion", ""),
                                                 lambda i=p["id"]: self.poner_perfil(i)) for p in self.perfiles}

    def poner_perfil(self, pid):
        if pid != perfil_activo():
            escribir_texto(ACTIVO, pid)
            arrancar_servicio()
        self.refrescar()

    def saltar(self, paso):
        ids = [p["id"] for p in self.perfiles]
        if ids:
            i = ids.index(perfil_activo()) if perfil_activo() in ids else 0
            self.poner_perfil(ids[(i + paso) % len(ids)])

    # ======== Gatillos ========
    def hoja_gatillos(self, hoja):
        self.titulo(hoja, "Gatillos", "Resistencia y golpe de cada gatillo. Sustituye al del perfil que tengas puesto.")
        fila = Gtk.Box(homogeneous=True)
        self.pestanas = {}
        for g, texto in (("l2", "L2 · Izquierdo"), ("r2", "R2 · Derecho")):
            self.pestanas[g] = boton(texto, "pestana", lambda k=g: self.ver_gatillo(k))
            fila.append(self.pestanas[g])
        hoja.append(fila)
        self.pila_gatillo = Gtk.Stack(vhomogeneous=False, transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.op_efectos = {}
        for g in ("l2", "r2"):
            caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            s = self.seccion(caja)
            lista = [{"id": "perfil", "nombre": "El del perfil", "descripcion": "Cada perfil usa su propio gatillo."}]
            for e in lista + self.efectos[g]:
                self.op_efectos[g, e["id"]] = self.opcion(s, e["nombre"], e.get("descripcion", ""),
                                                          lambda i=e["id"], k=g: self.poner_efecto(k, i))
            self.pila_gatillo.add_named(caja, g)
        hoja.append(self.pila_gatillo)
        self.ver_gatillo("r2")

    def ver_gatillo(self, g):
        self.pila_gatillo.set_visible_child_name(g)
        for k, b in self.pestanas.items():
            marcar(b, "activa", k == g)

    def efecto(self, g):
        return leer_texto(EFECTO_ACTIVO if g == "r2" else EFECTO_L2_ACTIVO, "perfil")

    def poner_efecto(self, g, eid):
        escribir_texto(EFECTO_ACTIVO if g == "r2" else EFECTO_L2_ACTIVO, eid)
        self.refrescar()

    # ======== Luz ========
    def hoja_luz(self, hoja):
        self.titulo(hoja, "Luz", "Cada perfil guarda su propio color.")
        s = self.seccion(hoja, "Barra de luz")
        self.t_luz = etiqueta("", "nombre")
        s.append(self.t_luz)
        fila = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=9, min_children_per_line=9,
                           column_spacing=1, row_spacing=4, halign=Gtk.Align.START)
        self.op_luz = {}
        for nombre, rgb in COLORES:
            b = Gtk.Button(child=Muestra([v / 255 for v in rgb]), css_classes=["muestra"], tooltip_text=nombre)
            b.connect("clicked", lambda _b, c=rgb: self.poner_color(c))
            fila.append(b)
            self.op_luz[rgb] = b
        s.append(fila)
        botones = Gtk.Box(spacing=8)
        botones.append(boton("Otro color", "claro chico", self.elegir_color))
        self.b_original = boton("Usar el del perfil", "claro chico", self.color_original)
        botones.append(self.b_original)
        s.append(botones)

        s = self.seccion(hoja, "Desde el control", "También puedes cambiar la luz sin abrir esta ventana.")
        for n, (t, d) in enumerate([("Mantén pulsado el botón PS", "Las luces blancas parpadean."),
                                    ("Gira el stick derecho", "Cada dirección es un color."),
                                    ("Suelta PS", "Se guarda en el perfil actual. PS y ✕ vuelve al original.")], 1):
            f = Gtk.Box(spacing=14)
            f.append(etiqueta(str(n), "dato", width_chars=2, valign=Gtk.Align.START))
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            c.append(etiqueta(t, "nombre")); c.append(etiqueta(d, "nota", wrap=True))
            f.append(c); s.append(f)

    def color_actual(self):
        pid = perfil_activo()
        p = next((x for x in self.perfiles if x["id"] == pid), {})
        return tuple(self.pers.get(pid, {}).get("color") or p.get("color", (0, 100, 255)))

    def poner_color(self, rgb):
        self.pers.setdefault(perfil_activo(), {})["color"] = [int(v) for v in rgb]
        self.luego("pers", self.guardar_pers)
        self.refrescar()

    def color_original(self):
        self.pers.get(perfil_activo(), {}).pop("color", None)
        self.luego("pers", self.guardar_pers)
        self.refrescar()

    def elegir_color(self):
        rgba = Gdk.RGBA(); rgba.parse("rgb(%d,%d,%d)" % self.color_actual())
        def listo(d, res):
            try:
                c = d.choose_rgba_finish(res)
            except GLib.Error:
                return                              # la persona cerró el selector
            self.poner_color([round(v * 255) for v in (c.red, c.green, c.blue)])
        Gtk.ColorDialog(with_alpha=False, title="Color de la barra de luz").choose_rgba(self, rgba, None, listo)

    def guardar_pers(self):
        guardar_json(PERSONALIZADO, {k: v for k, v in self.pers.items() if v.get("partes") or v.get("color")})
        self._mt = self.fecha_pers()

    # ======== Modos ========
    def hoja_modos(self, hoja):
        self.titulo(hoja, "Modos", "Reacciones especiales del control. Enciende las que quieras.")
        s = self.seccion(hoja)
        s.set_spacing(20)
        estado = leer_json(GOOFY, {})
        for clave, nombre, como, prueba in MODOS:
            sw = Gtk.Switch(active=bool(estado.get(clave, clave == "susto" and not os.path.exists(GRITO_APAGADO))))
            sw.connect("notify::active", self.al_cambiar_modo, clave)
            controles = [sw]
            if prueba:
                controles.insert(0, boton("Probar", "claro chico", lambda p=prueba: self.probar(p)))
            self.fila(s, nombre, como, *controles)
        self.seccion(hoja, None, "Con cable, los sonidos salen por el altavoz del control. Por Bluetooth, por las bocinas de la "
                                 "computadora. Algunos modos usan luces que parpadean rápido.")

    def al_cambiar_modo(self, sw, _, clave):
        estado = leer_json(GOOFY, {})
        estado[clave] = sw.get_active()
        guardar_json(GOOFY, estado)
        if clave == "susto":                        # interruptor antiguo que también lee el motor
            if sw.get_active():
                if os.path.exists(GRITO_APAGADO):
                    os.remove(GRITO_APAGADO)
            else:
                open(GRITO_APAGADO, "w").close()

    def probar(self, archivo):
        if not conexion():
            return self.aviso("Conecta el control para probarlo")
        if not self.encendidos():
            return self.aviso("Enciende los efectos para probarlo")
        open(_ruta(archivo), "w").close()

    # ======== Ajustes ========
    def hoja_ajustes(self, hoja):
        self.titulo(hoja, "Ajustes", "Sensibilidad de los sticks y aspecto de la ventana.")
        s = self.seccion(hoja, "Sticks", "1.0 es la velocidad normal. No tiene efecto cuando el juego lee el control original.")
        for titulo, clave, mn, mx, paso in [("Derecho, horizontal", "der_horizontal", 0.5, 2.5, 0.1),
                                            ("Derecho, vertical", "der_vertical", 0.5, 2.5, 0.1),
                                            ("Izquierdo, horizontal", "izq_horizontal", 0.5, 2.5, 0.1),
                                            ("Izquierdo, vertical", "izq_vertical", 0.5, 2.5, 0.1),
                                            ("Zona muerta", "zona_muerta", 0.0, 0.25, 0.01)]:
            esc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, mn, mx, paso)
            esc.set_digits(2 if paso < 0.1 else 1); esc.set_draw_value(True)
            esc.set_value_pos(Gtk.PositionType.RIGHT); esc.set_size_request(190, -1)
            esc.set_value(self.sticks[clave])
            esc.connect("value-changed", self.al_mover_stick, clave)
            self.fila(s, titulo, None, esc)
        s = self.seccion(hoja, "Apariencia")
        self.op_tema = {k: self.opcion(s, n, "", lambda t=k: self.poner_tema(t))
                        for k, n in (("claro", "Claro"), ("oscuro", "Oscuro"), ("sistema", "Como el sistema"))}

    def al_mover_stick(self, esc, clave):
        self.sticks[clave] = round(esc.get_value(), 2)
        self.luego("sticks", lambda: guardar_json(STICKS, self.sticks))

    def poner_tema(self, tema, guardar=True):
        self.apariencia["tema"] = tema
        E = Adw.ColorScheme
        self.gestor.set_color_scheme({"claro": E.FORCE_LIGHT, "oscuro": E.FORCE_DARK}.get(tema, E.DEFAULT))
        self.pintar_tema()
        if guardar:
            guardar_json(APARIENCIA, self.apariencia)
            self.refrescar()

    def pintar_tema(self):
        self.css.load_from_string(CSS % (OSCURO if self.gestor.get_dark() else CLARO))
        if hasattr(self, "escenario"):
            self.escenario.queue_draw()

    # ======== estado ========
    def alternar_efectos(self):
        if self.encendidos():
            open(APAGADO, "w").close()
        else:
            if os.path.exists(APAGADO):
                os.remove(APAGADO)
            arrancar_servicio()
        self.actualizar()

    def encendidos(self):
        return servicio_activo() and not os.path.exists(APAGADO)

    def luego(self, clave, funcion):
        """Guarda un poco después, para no escribir en cada movimiento."""
        if clave in self.guardados:
            GLib.source_remove(self.guardados[clave][0])
        def ahora():
            del self.guardados[clave]
            funcion()
            return False
        self.guardados[clave] = (GLib.timeout_add(200, ahora), funcion)

    def aviso(self, texto):
        self.tostadas.add_toast(Adw.Toast(title=texto, timeout=3))

    def estado_dibujo(self):
        l = self.lector
        e = {"color": self.color, "oscuro": self.gestor.get_dark()}
        if l:
            e.update(pulsados=l.pulsados, l2=l.l2, r2=l.r2, sticks=tuple(l.sticks))
        return e

    @property
    def color(self):
        if self.firma is None:
            self.firma = self.color_actual()
        return self.firma

    def refrescar(self):
        """Pone al día todo lo que depende de los archivos."""
        pid = perfil_activo()
        self.firma = color = self.color_actual()
        perfil = next((p["nombre"] for p in self.perfiles if p["id"] == pid), pid)
        for i, b in self.op_perfiles.items():
            b.elegir(i == pid)
            marcar(self.puntos[i], "activa", i == pid)
        nombres = {}
        for g in ("l2", "r2"):
            activo = self.efecto(g)
            for (k, i), b in self.op_efectos.items():
                if k == g:
                    b.elegir(i == activo)
            nombres[g] = next((e["nombre"] for e in self.efectos[g] if e["id"] == activo), "del perfil")
        nombre_luz = next((n for n, c in COLORES if c == color), "Personalizada")
        for c, b in self.op_luz.items():
            marcar(b, "elegida", c == color)
        self.t_luz.set_label(nombre_luz)
        self.b_original.set_sensitive(bool(self.pers.get(pid, {}).get("color")))
        for k, b in self.op_tema.items():
            b.elegir(k == self.apariencia["tema"])
        self.b_perfil.set_label(perfil)
        self.b_resumen.set_label(f"L2 {nombres['l2']}  ·  R2 {nombres['r2']}  ·  Luz {nombre_luz.lower()}")
        self.escenario.queue_draw()

    @staticmethod
    def fecha_pers():
        try:
            return os.path.getmtime(PERSONALIZADO)
        except OSError:
            return None

    def actualizar(self):
        """Cada 3 s: batería, conexión y cambios hechos desde el control."""
        cap, est = bateria()
        con = conexion()
        if con is None:
            self.b_bateria.set_label("Sin control"); self.b_estado.set_label("Conéctalo por USB o Bluetooth")
        else:
            self.b_bateria.set_label("—" if cap is None else f"{cap} %")
            estados = {"Charging": "Cargando", "Full": "Carga completa"}
            self.b_estado.set_label(estados.get(est, "Batería") + f" · {con}")
        si = self.encendidos()
        self.datos["bateria"].set_label("—" if con is None or cap is None else f"{cap} %")
        self.datos["conexion"].set_label(con or "—")
        self.datos["efectos"].set_label("Activos" if si else "Apagados")
        self.b_efectos.set_label("Apagar efectos" if si else "Activar efectos")
        marcar(self.b_efectos, "azul", not si); marcar(self.b_efectos, "claro", si)
        mt = self.fecha_pers()
        if mt != getattr(self, "_mt", 0) and "pers" not in self.guardados:
            self._mt = mt
            self.pers = leer_json(PERSONALIZADO, {})
        self.refrescar()
        return True


def _avisar_errores(tipo, error, traza):
    app = Gtk.Application.get_default()
    ventana = app and app.props.active_window
    if isinstance(error, OSError) and hasattr(ventana, "aviso"):
        ventana.aviso("No se pudo guardar: " + (error.strerror or str(error)))
    sys.__excepthook__(tipo, error, traza)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id="io.github.madco_py.DualSenseControl")

    def do_activate(self):
        (self.props.active_window or Ventana(self)).present()


if __name__ == "__main__":
    sys.excepthook = _avisar_errores
    sys.exit(App().run(sys.argv))
