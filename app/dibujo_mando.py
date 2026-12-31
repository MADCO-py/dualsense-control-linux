"""Dibujo del control a línea fina, hecho solo con Cairo (sin imágenes externas).

Es una silueta transparente. Cada pieza es una capa que se pinta una sola vez; la ventana las mueve,
las encoge un poco y les sube la sombra según cuánto se aprieten. Para sacar un PNG:

    python3 dibujo_mando.py salida.png [claro|oscuro] [r,g,b]
"""
import math
import sys

import cairo

ANCHO, ALTO = 1000, 700
ESCALA = 2                      # las capas se guardan al doble para que se vean nítidas
TINTA = {False: (0.090, 0.102, 0.125), True: (0.945, 0.948, 0.955)}     # según sea fondo claro u oscuro
FONDO = {False: (1, 1, 1), True: (0, 0, 0)}
FINA, MEDIA, GRUESA = 1.3, 1.9, 2.5

STICKS = {"l3": (347, 388), "r3": (653, 388)}
R_POZO, R_TAPA, RECORRIDO = 64, 47, 15
CRUCETA = (205, 246)
ACCION = {"triangulo": (795, 186), "circulo": (855, 246), "x": (795, 306), "cuadrado": (735, 246)}
R_ACCION = 27
DOS_PI = 2 * math.pi


# ---------------- utilidades ----------------
def _redondo(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _circulo(cr, x, y, r):
    cr.new_sub_path()
    cr.arc(x, y, r, 0, DOS_PI)
    cr.close_path()


def _espejo(cr):
    cr.translate(ANCHO, 0)
    cr.scale(-1, 1)


def _borde_suave(cr, forma, color, alfa, ancho, dx=0, dy=0, pasos=22):
    """Sombra o luz difuminada hacia dentro del borde de una forma."""
    cr.save()
    forma(cr)
    cr.clip()
    cr.translate(dx, dy)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    for i in range(pasos):
        t = (i + 1) / pasos
        forma(cr)
        cr.set_line_width(2 * ancho * t)
        cr.set_source_rgba(*color, alfa / pasos * 1.6)
        cr.stroke()
    cr.restore()


# ---------------- formas ----------------
def contorno(cr):
    """Silueta completa."""
    cr.new_path()
    cr.move_to(500, 94)
    cr.line_to(330, 94)
    cr.curve_to(280, 94, 236, 96, 204, 110)
    cr.curve_to(150, 134, 116, 196, 96, 272)
    cr.curve_to(68, 380, 36, 494, 38, 578)
    cr.curve_to(40, 640, 72, 672, 112, 667)
    cr.curve_to(160, 660, 188, 612, 214, 562)
    cr.curve_to(240, 512, 266, 484, 322, 481)
    cr.curve_to(380, 478, 440, 478, 500, 478)
    cr.curve_to(560, 478, 620, 478, 678, 481)
    cr.curve_to(734, 484, 760, 512, 786, 562)
    cr.curve_to(812, 612, 840, 660, 888, 667)
    cr.curve_to(928, 672, 960, 640, 962, 578)
    cr.curve_to(964, 494, 932, 380, 904, 272)
    cr.curve_to(884, 196, 850, 134, 796, 110)
    cr.curve_to(764, 96, 720, 94, 670, 94)
    cr.close_path()


def carcasa(cr):
    """Carcasa izquierda (la derecha es su espejo)."""
    cr.new_path()
    cr.move_to(318, 94)
    cr.curve_to(276, 94, 236, 96, 204, 110)
    cr.curve_to(150, 134, 116, 196, 96, 272)
    cr.curve_to(68, 380, 36, 494, 38, 578)
    cr.curve_to(40, 640, 72, 672, 112, 667)
    cr.curve_to(152, 661, 178, 622, 200, 578)
    cr.curve_to(230, 516, 252, 468, 257, 408)
    cr.curve_to(261, 356, 288, 318, 334, 306)
    cr.curve_to(341, 303, 342, 296, 340, 286)
    cr.close_path()


def touchpad(cr):
    cr.new_path()
    cr.move_to(334, 94)
    cr.line_to(666, 94)
    cr.line_to(650, 268)
    cr.curve_to(648, 288, 638, 297, 618, 298)
    cr.curve_to(560, 301, 440, 301, 382, 298)
    cr.curve_to(362, 297, 352, 288, 350, 268)
    cr.close_path()


def _tira_luz(cr):
    cr.new_path()
    cr.move_to(326, 101)
    cr.line_to(342.5, 268)
    cr.curve_to(344.5, 289, 352, 301, 372, 304)


def _gatillo(cr):
    cr.new_path()
    cr.move_to(176, 92)
    cr.curve_to(174, 56, 184, 26, 208, 17)
    cr.curve_to(232, 9, 268, 10, 288, 18)
    cr.curve_to(302, 25, 306, 54, 306, 92)
    cr.close_path()


def _bumper(cr):
    cr.new_path()
    cr.move_to(166, 128)
    cr.curve_to(166, 98, 178, 80, 204, 75)
    cr.curve_to(236, 69, 274, 69, 304, 74)
    cr.curve_to(316, 77, 320, 86, 320, 98)
    cr.line_to(320, 118)
    cr.close_path()


def _petalo(cr, ang):
    """Un botón de la cruceta: cápsula que termina en punta hacia el centro."""
    cx, cy = CRUCETA
    cr.save()
    cr.translate(cx, cy)
    cr.rotate(ang)
    cr.new_path()
    cr.move_to(13, 0)
    cr.line_to(31, -20)
    cr.curve_to(33, -22, 36, -23, 39, -23)
    cr.line_to(61, -21)
    cr.curve_to(69, -20, 72, -15, 72, -8)
    cr.line_to(72, 8)
    cr.curve_to(72, 15, 69, 20, 61, 21)
    cr.line_to(39, 23)
    cr.curve_to(36, 23, 33, 22, 31, 20)
    cr.close_path()
    cr.restore()


ANGULOS = {"derecha": 0, "abajo": math.pi / 2, "izquierda": math.pi, "arriba": -math.pi / 2}


# ---------------- piezas ----------------
def _trazo(cr, color, grosor, alfa=1):
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_source_rgba(*color, alfa)
    cr.set_line_width(grosor)
    cr.stroke()


def _paralela(cr, forma, distancia, color, alfa, grosor=FINA):
    """Línea por dentro de la forma, siempre a la misma distancia del borde."""
    cr.save()
    forma(cr); cr.clip()
    cr.push_group()
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    forma(cr); cr.set_source_rgb(*color); cr.set_line_width(2 * distancia + grosor); cr.stroke()
    cr.set_operator(cairo.OPERATOR_CLEAR)
    forma(cr); cr.set_line_width(2 * distancia - grosor); cr.stroke()
    cr.pop_group_to_source()
    cr.paint_with_alpha(alfa)
    cr.restore()


def _pieza(cr, forma, oscuro, grosor=MEDIA):
    """Contorno que tapa lo que tiene detrás."""
    forma(cr); cr.set_source_rgb(*FONDO[oscuro]); cr.fill()
    forma(cr); _trazo(cr, TINTA[oscuro], grosor)


def _hundido(cr, forma, oscuro, ancho=11):
    """La sombra de una pieza apretada."""
    tinta = TINTA[oscuro]
    forma(cr); cr.set_source_rgba(*tinta, 0.13); cr.fill()
    _borde_suave(cr, forma, tinta, 0.42, ancho, dy=2)
    forma(cr); _trazo(cr, tinta, GRUESA)


def _punto(x, y, r):
    def forma(cr):
        cr.new_path()
        _circulo(cr, x, y, r)
    return forma


def _pildora(x, giro):
    def forma(cr):
        cr.save()
        cr.translate(x, 142); cr.rotate(giro)
        cr.new_path(); _redondo(cr, -6, -17, 12, 34, 6)
        cr.restore()
    return forma


def _espejada(forma):
    def otra(cr):
        cr.save(); _espejo(cr); forma(cr); cr.restore()
    return otra


def _petalo_de(nombre):
    return lambda cr: _petalo(cr, ANGULOS[nombre])


FORMAS = {"l2": _gatillo, "r2": _espejada(_gatillo), "l1": _bumper, "r1": _espejada(_bumper), "touchpad": touchpad,
          "crear": _pildora(290, -0.10), "opciones": _pildora(710, 0.10), "ps": _punto(500, 388, 23)}
FORMAS.update({n: _petalo_de(n) for n in ANGULOS})
FORMAS.update({n: _punto(x, y, R_ACCION) for n, (x, y) in ACCION.items()})
FORMAS.update({n: _punto(x, y, R_TAPA) for n, (x, y) in STICKS.items()})

# pieza: (x, y, ancho, alto, centro para encogerse)
CAJAS = {"l2": (160, 0, 160, 100), "r2": (680, 0, 160, 100), "l1": (150, 56, 182, 84), "r1": (668, 56, 182, 84),
         "crear": (264, 112, 52, 60), "opciones": (684, 112, 52, 60), "ps": (468, 356, 64, 64),
         "touchpad": (324, 88, 352, 220), "arriba": (174, 166, 62, 74), "abajo": (174, 252, 62, 74),
         "izquierda": (125, 215, 74, 62), "derecha": (211, 215, 74, 62)}
for _n, (_x, _y) in ACCION.items():
    CAJAS[_n] = (_x - 32, _y - 32, 64, 64)
for _n, (_x, _y) in STICKS.items():
    CAJAS[_n] = (_x - 54, _y - 54, 108, 108)

ENCIMA = ["crear", "opciones", "arriba", "abajo", "izquierda", "derecha",
          "triangulo", "circulo", "x", "cuadrado", "ps", "l3", "r3"]


def _simbolo(cr, nombre, oscuro):
    cx, cy = ACCION[nombre]
    cr.new_path()
    if nombre == "triangulo":
        cr.move_to(cx, cy - 12.5); cr.line_to(cx + 11.5, cy + 7); cr.line_to(cx - 11.5, cy + 7); cr.close_path()
    elif nombre == "circulo":
        cr.arc(cx, cy, 10.5, 0, DOS_PI)
    elif nombre == "x":
        for s in (1, -1):
            cr.move_to(cx - 9, cy - 9 * s); cr.line_to(cx + 9, cy + 9 * s)
    else:
        cr.rectangle(cx - 9, cy - 9, 18, 18)
    _trazo(cr, TINTA[oscuro], MEDIA)


def _pintar_pieza(cr, nombre, oscuro):
    tinta = TINTA[oscuro]
    forma = FORMAS[nombre]
    _pieza(cr, forma, oscuro)
    if nombre in ACCION:
        _simbolo(cr, nombre, oscuro)
    elif nombre in STICKS:
        x, y = STICKS[nombre]
        _punto(x, y, R_TAPA - 8)(cr); _trazo(cr, tinta, FINA, 0.75)
        _punto(x, y, R_TAPA - 13)(cr); _trazo(cr, tinta, FINA, 0.28)
    elif nombre in ("l2", "r2", "l1", "r1"):
        _paralela(cr, forma, 6, tinta, 0.28)
    elif nombre == "ps":
        _punto(500, 388, 17.5)(cr); _trazo(cr, tinta, FINA, 0.45)
    elif nombre in ANGULOS:
        cr.save()
        cr.translate(*CRUCETA); cr.rotate(ANGULOS[nombre])
        cr.new_path(); cr.move_to(59, 0); cr.line_to(50, -5.5); cr.line_to(50, 5.5); cr.close_path()
        cr.restore()
        _trazo(cr, tinta, FINA, 0.8)


def _base(cr, oscuro):
    tinta = TINTA[oscuro]
    contorno(cr); cr.set_source_rgb(*FONDO[oscuro]); cr.fill()
    _paralela(cr, contorno, 7, tinta, 0.22)
    # uniones de la carcasa
    for lado in (0, 1):
        cr.save()
        if lado:
            _espejo(cr)
        cr.new_path()
        cr.move_to(318, 94); cr.line_to(340, 286)
        cr.curve_to(342, 296, 341, 303, 334, 306)
        cr.curve_to(288, 318, 261, 356, 257, 408)
        cr.curve_to(252, 468, 230, 516, 200, 578)
        cr.curve_to(186, 606, 168, 640, 138, 657)
        _trazo(cr, tinta, MEDIA)
        _punto(*CRUCETA, 88)(cr); _trazo(cr, tinta, FINA, 0.16)
        cr.restore()
    touchpad(cr); _trazo(cr, tinta, MEDIA)
    _paralela(cr, touchpad, 6, tinta, 0.20)
    contorno(cr); _trazo(cr, tinta, GRUESA)
    for fila, n in enumerate((7, 8, 7)):          # altavoz
        for i in range(n):
            _punto(500 + (i - (n - 1) / 2) * 11, 324 + fila * 9.5, 2.1)(cr); _trazo(cr, tinta, 1.1, 0.7)
    cr.new_path(); _redondo(cr, 482, 432, 36, 10, 5); _trazo(cr, tinta, FINA)
    _punto(500, 457, 1.8)(cr); cr.set_source_rgba(*tinta, 0.8); cr.fill()
    for x, y in STICKS.values():
        _punto(x, y, R_POZO)(cr); _trazo(cr, tinta, MEDIA)
        _punto(x, y, R_POZO - 5)(cr); _trazo(cr, tinta, FINA, 0.25)


def _luz(cr, color, oscuro):
    rgb = tuple(c / 255 for c in color)
    if max(rgb) < 0.02:
        return
    clara = min(rgb) > 0.8 and not oscuro       # luz blanca sobre fondo blanco: se dibuja en gris
    linea = (0.74, 0.74, 0.74) if clara else rgb
    for lado in (0, 1):
        cr.save()
        if lado:
            _espejo(cr)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i in range(20):
            _tira_luz(cr)
            _trazo(cr, linea, 44 * (1 - i / 20) ** 2 + 5, 0.016)
        _tira_luz(cr); _trazo(cr, linea, 5)
        cr.restore()
    for i in range(5):                            # luces de jugador
        _punto(480 + i * 10, 308.5, 1.8)(cr)
        cr.set_source_rgba(*TINTA[oscuro], 0.9 if i == 2 else 0.22); cr.fill()


class Capa:
    """Un trozo del dibujo ya pintado: superficie y su sitio (en unidades del dibujo)."""
    def __init__(self, pintar, x=0, y=0, w=ANCHO, h=ALTO):
        self.x, self.y, self.w, self.h = x, y, w, h
        self.sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, w * ESCALA, h * ESCALA)
        cr = cairo.Context(self.sup)
        cr.scale(ESCALA, ESCALA)
        cr.translate(-x, -y)
        pintar(cr)
        self.sup.flush()


class Mando:
    """Guarda las capas y dice, para un estado, cuáles van, dónde y con cuánta sombra."""
    def __init__(self, convertir=lambda capa: capa):
        self.convertir, self.guardadas = convertir, {}

    def capa(self, clave, pintar, caja=()):
        if clave not in self.guardadas:
            self.guardadas[clave] = self.convertir(Capa(pintar, *caja))
        return self.guardadas[clave]

    def pieza(self, n, nivel, oscuro, dx=0, dy=0, encoger=0.0):
        escala = 1 - encoger * nivel
        if n != "touchpad":
            yield self.capa((n, oscuro), lambda cr: _pintar_pieza(cr, n, oscuro), CAJAS[n]), dx, dy, escala, 1
        if nivel > 0.01:
            yield (self.capa((n, oscuro, "hundido"), lambda cr: _hundido(cr, FORMAS[n], oscuro), CAJAS[n]),
                   dx, dy, escala, nivel)

    def capas(self, e):
        """e: color, oscuro, niveles {pieza: 0-1}, l2, r2 (0-255), sticks (lx, ly, rx, ry).
        Devuelve (capa, dx, dy, escala, opacidad) de atrás hacia delante."""
        niveles, oscuro = e.get("niveles", {}), bool(e.get("oscuro"))
        color = tuple(e.get("color", (0, 100, 255)))
        for n in ("l2", "r2"):
            nivel = e.get(n, 0) / 255
            yield from self.pieza(n, nivel, oscuro, dy=22 * nivel)
        for n in ("l1", "r1"):
            nivel = niveles.get(n, 0)
            yield from self.pieza(n, nivel, oscuro, dy=6 * nivel)
        yield self.capa(("base", oscuro), lambda cr: _base(cr, oscuro)), 0, 0, 1, 1
        for k in [k for k in self.guardadas if k[0] == "luz" and k[1:] != (color, oscuro)]:
            del self.guardadas[k]
        yield self.capa(("luz", color, oscuro), lambda cr: _luz(cr, color, oscuro)), 0, 0, 1, 1
        yield from self.pieza("touchpad", niveles.get("touchpad", 0), oscuro)
        lx, ly, rx, ry = e.get("sticks", (128,) * 4)
        mover = {"l3": (lx, ly), "r3": (rx, ry)}
        for n in ENCIMA:
            dx, dy = [(v - 128) / 128 * RECORRIDO for v in mover.get(n, (128, 128))]
            yield from self.pieza(n, niveles.get(n, 0), oscuro, dx, dy, 0.09)


def dibujar(cr, ancho, alto, e, mando=None):
    """Junta todas las capas sobre un contexto de Cairo (para sacar imágenes)."""
    s = min(ancho / ANCHO, alto / ALTO)
    cr.save()
    cr.translate((ancho - ANCHO * s) / 2, (alto - ALTO * s) / 2)
    cr.scale(s, s)
    for capa, dx, dy, escala, alfa in (mando or Mando()).capas(e):
        cr.save()
        cr.translate(capa.x + dx + capa.w * (1 - escala) / 2, capa.y + dy + capa.h * (1 - escala) / 2)
        cr.scale(escala / ESCALA, escala / ESCALA)
        cr.set_source_surface(capa.sup, 0, 0)
        cr.paint_with_alpha(alfa)
        cr.restore()
    cr.restore()


if __name__ == "__main__":
    salida = sys.argv[1] if len(sys.argv) > 1 else "control.png"
    estado = {"oscuro": len(sys.argv) > 2 and sys.argv[2] == "oscuro",
              "color": [int(v) for v in sys.argv[3].split(",")] if len(sys.argv) > 3 else [0, 100, 255]}
    sup = cairo.ImageSurface(cairo.FORMAT_ARGB32, ANCHO * 2, ALTO * 2)
    lienzo = cairo.Context(sup)
    lienzo.set_source_rgb(*FONDO[estado["oscuro"]]); lienzo.paint()
    dibujar(lienzo, ANCHO * 2, ALTO * 2, estado)
    sup.write_to_png(salida)
