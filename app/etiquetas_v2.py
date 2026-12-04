"""Etiquetas RUMM diseño V2 (código de barras EAN-13) en hojas A4 APLI 10558.

Port a fpdf2 del generador que se ha usado en producción con RUMM (original en
referencia/original_reportlab/etiqueta_rumm_v2_apli.py, hecho con reportlab). Mismo diseño, mismas medidas.
Solo depende de fpdf2 y de los recursos de app/recursos_etiquetas/. La integración con la app está en app/etiquetas.py.

Uso como módulo:
    from etiquetas_v2 import Etiqueta, hoja_a4_pdf, generar_lote
    e = Etiqueta(ref="RUM988017", nombre="SHIRT EMBER", color="PINK", genero="MEN", talla="M",
                 tallas=["S", "M", "L", "XL"], pvp=50, gtin="8436625035684", proveedor="PROVEEDOR EJEMPLO S.L.")
    pdf_bytes = hoja_a4_pdf(e)                     # una hoja A4 con 44 etiquetas iguales
    zip_bytes, informe = generar_lote([e, ...])    # ZIP: una carpeta por proveedor, <REF>_<TALLA>.pdf

Uso por línea de comandos:
    python etiquetas_v2.py entrada.json salida.zip     # lista de etiquetas en JSON (ver ejemplos/)
    python etiquetas_v2.py --ejemplo salida.pdf        # hoja de muestra
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field

from fpdf import FPDF

# Fuentes Geist Mono (SIL OFL) y logos RUMM; en la app van en app/recursos_etiquetas (también dentro del .app)
RECURSOS = os.environ.get("RUMM_RECURSOS") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "recursos_etiquetas")

# ----------------------------------------------------------------------------- medidas (mm)
PT = 25.4 / 72                       # 1 punto en mm
LW, LH = 48.5, 25.4                   # etiqueta APLI 10558
COLS, ROWS = 4, 11                    # 44 por hoja
A4W, A4H = 210.0, 297.0
MX, MY = (A4W - COLS * LW) / 2, (A4H - ROWS * LH) / 2      # 8,0 mm laterales · 8,8 mm arriba/abajo

# ----------------------------------------------------------------------------- colores del manual de marca
CRYSTAL = (0xEC, 0xF0, 0xF0)   # Crystal Grey (no se usa en la etiqueta, reservado)
STONE = (0x59, 0x60, 0x67)     # Stone Grey: textos secundarios, línea, tallas no marcadas
BLACKBLUE = (0x18, 0x24, 0x2B) # Black blue: lomo y caja de la talla actual
BLACK = (0, 0, 0)              # Negro puro: nombre, precio, cuadrados, código de barras
WHITE = (255, 255, 255)

# ----------------------------------------------------------------------------- tallas
ORDEN_TALLAS = ["XXS", "XS", "XS/S", "S", "M", "M/L", "L", "XL", "XXL", "XXXL", "36-40", "41-46", "ÚNICA"]
# Cómo se ve la talla en la etiqueta
TALLA_ETIQUETA = {"T.M (36-40)": "36-40", "T.L (41-46)": "41-46", "Ú": "ÚNICA", "U": "ÚNICA", "UNICA": "ÚNICA",
                  "ÚNICA": "ÚNICA", "Única": "ÚNICA", "TU": "ÚNICA"}
# Cómo va la talla en el nombre del archivo (sin barras, sin tildes)
TALLA_ARCHIVO = {"XS/S": "XS-S", "M/L": "M-L", "ÚNICA": "UNICA", "T.M (36-40)": "36-40", "T.L (41-46)": "41-46"}


def talla_etiqueta(t: str) -> str:
    t = " ".join(str(t or "").split())
    return TALLA_ETIQUETA.get(t, TALLA_ETIQUETA.get(t.upper(), t.upper()))


def talla_archivo(t: str) -> str:
    t = talla_etiqueta(t)
    t = TALLA_ARCHIVO.get(t, t)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9\-]", "-", t)


def ordenar_tallas(tallas) -> list:
    vistas = []
    for t in tallas:
        t = talla_etiqueta(t)
        if t and t not in vistas:
            vistas.append(t)
    return sorted(vistas, key=lambda t: (ORDEN_TALLAS.index(t) if t in ORDEN_TALLAS else len(ORDEN_TALLAS), t))


def formato_pvp(pvp) -> str:
    """50 → '50€' · 49.9 → '49,90€' · '50€' se deja igual. El PVP es CON IVA (precio de venta al público)."""
    if isinstance(pvp, str) and pvp.strip().endswith("€"):
        return pvp.strip()
    v = round(float(pvp), 2)
    return f"{int(v)}€" if v == int(v) else f"{v:.2f}".replace(".", ",") + "€"


# ----------------------------------------------------------------------------- EAN-13
_L = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
_G = [x.translate(str.maketrans("01", "10"))[::-1] for x in _L]
_R = [x.translate(str.maketrans("01", "10")) for x in _L]
_PARIDAD = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"]
_GUARDAS = set(range(0, 3)) | set(range(45, 50)) | set(range(92, 95))


def ean13_valido(gtin: str) -> bool:
    g = str(gtin or "").strip()
    if not re.fullmatch(r"\d{13}", g):
        return False
    t = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(g[:12]))
    return (10 - t % 10) % 10 == int(g[12])


def ean13_digito_control(doce: str) -> str:
    t = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(doce))
    return str((10 - t % 10) % 10)


def ean13_modulos(gtin: str) -> str:
    p = _PARIDAD[int(gtin[0])]
    s = "101"
    for i, c in enumerate(gtin[1:7]):
        s += (_L if p[i] == "L" else _G)[int(c)]
    s += "01010"
    for c in gtin[7:]:
        s += _R[int(c)]
    return s + "101"


# ----------------------------------------------------------------------------- datos de una etiqueta
@dataclass
class Etiqueta:
    ref: str                      # código de producto RUMM, p. ej. RUM988017 (nombre del archivo)
    nombre: str                   # nombre del modelo SIN color ni género, p. ej. "SHIRT EMBER"
    talla: str                    # talla de esta etiqueta
    tallas: list                  # escala completa del modelo (todas las tallas de la misma ref)
    pvp: object                   # PVP con IVA: número (50) o texto ("50€")
    gtin: str                     # EAN-13 de esta talla
    color: str = ""               # p. ej. "PINK" (vacío si el color ya va en el nombre)
    genero: str = ""              # "MEN" / "WOMEN" / "" (unisex)
    proveedor: str = ""           # carpeta del lote; vacío → "_SIN PROVEEDOR"
    temporada: str = "SS27"       # texto vertical junto a la referencia

    def validar(self) -> list:
        errores = []
        if not ean13_valido(self.gtin):
            errores.append(f"GTIN no válido (EAN-13): {self.gtin!r}")
        if not re.fullmatch(r"[A-Z0-9]+", str(self.ref or "")):
            errores.append(f"Referencia vacía o con caracteres raros: {self.ref!r}")
        if talla_etiqueta(self.talla) not in [talla_etiqueta(t) for t in self.tallas]:
            errores.append(f"La talla {self.talla!r} no está en la escala {self.tallas!r}")
        try:
            formato_pvp(self.pvp)
        except (TypeError, ValueError):
            errores.append(f"PVP no válido: {self.pvp!r}")
        if not str(self.nombre or "").strip():
            errores.append("Falta el nombre")
        return errores

    @property
    def archivo(self) -> str:
        return f"{self.ref}_{talla_archivo(self.talla)}.pdf"


def separar_nombre(nombre_completo: str, color: str = "", genero: str = "") -> tuple:
    """'SHIRT EMBER PINK MEN', 'PINK', 'MEN' → ('SHIRT EMBER', 'PINK').
    Quita el género y el color del final del nombre para no repetirlos (van en la segunda línea).
    Si el color está en medio del nombre, se deja en el nombre y no se repite."""
    n = " ".join(str(nombre_completo or "").upper().split())
    g = " ".join(str(genero or "").upper().split())
    c = " ".join(str(color or "").upper().split())
    if g and n.endswith(" " + g):
        n = n[: -len(g)].strip()
    if c and n.endswith(" " + c):
        return n[: -len(c)].strip(), c
    return n, ("" if c and c in n else c)


# ----------------------------------------------------------------------------- dibujo
class _PDF(FPDF):
    def __init__(self, **kw):
        super().__init__(unit="mm", **kw)
        self.set_auto_page_break(False)
        self.set_margins(0, 0, 0)
        for alias, f in (("GM", "GeistMono-Medium.ttf"), ("GR", "GeistMono-Regular.ttf"), ("GS", "GeistMono-SemiBold.ttf")):
            self.add_font(alias, "", os.path.join(RECURSOS, f))


def _w(pdf, txt, font, size):
    pdf.set_font(font, size=size)
    return pdf.get_string_width(txt)


def _codigo(pdf, gtin, x, y_base, mod, h, ext):
    """EAN-13 vectorial. (x, y_base) = esquina inferior izquierda de las barras normales, en mm desde arriba."""
    pdf.set_fill_color(*BLACK)
    b = ean13_modulos(gtin)
    i = 0
    while i < 95:
        if b[i] == "1":
            j = i
            while j < 95 and b[j] == "1" and ((j in _GUARDAS) == (i in _GUARDAS)):
                j += 1
            baja = ext if i in _GUARDAS else 0
            pdf.rect(x + i * mod, y_base - h, (j - i) * mod, h + baja, style="F")
            i = j
        else:
            i += 1
    pdf.set_text_color(*BLACK)
    pdf.set_font("GR", size=6.4)
    ty = y_base + ext - 0.1   # línea base de los dígitos
    pdf.text(x - 1.2 * mod - pdf.get_string_width(gtin[0]), ty, gtin[0])
    for k, ch in enumerate(gtin[1:7]):
        pdf.text(x + (3 + 7 * k + 3.5) * mod - pdf.get_string_width(ch) / 2, ty, ch)
    for k, ch in enumerate(gtin[7:]):
        pdf.text(x + (50 + 7 * k + 3.5) * mod - pdf.get_string_width(ch) / 2, ty, ch)


def dibujar_etiqueta(pdf: FPDF, ox: float, oy: float, e: Etiqueta):
    """Dibuja una etiqueta de 48,5 × 25,4 mm con su esquina superior izquierda en (ox, oy) mm."""
    errores = e.validar()
    if errores:
        raise ValueError(f"{e.ref} {e.talla}: " + "; ".join(errores))
    Y = lambda y_desde_abajo: oy + LH - y_desde_abajo          # el diseño se midió desde abajo
    talla = talla_etiqueta(e.talla)
    tallas = ordenar_tallas(e.tallas)
    pvp = formato_pvp(e.pvp)
    nombre = " ".join(str(e.nombre).upper().split())
    color = " ".join(str(e.color or "").upper().split())
    genero = " ".join(str(e.genero or "").upper().split())

    # Lomo Black blue (7,2 mm) con el logo R U M M® en vertical y el corredor pixelado abajo
    sp = 7.2
    pdf.set_fill_color(*BLACKBLUE)
    pdf.rect(ox, oy, sp, LH, style="F")
    lw, lh = 15.6, 15.6 * 569 / 3644
    px, py = ox + sp / 2 + lh / 2, Y(8.2)
    with pdf.rotation(90, x=px, y=py):
        pdf.image(os.path.join(RECURSOS, "logo_white.png"), x=px, y=py - lh, w=lw, h=lh)
    rw = 3.2
    rh = rw * 481 / 370
    pdf.image(os.path.join(RECURSOS, "runner_white.png"), x=ox + (sp - rw) / 2, y=Y(1.7) - rh, w=rw, h=rh)

    # Cuatro cuadrados negros (identificador de prenda del manual), 0,85 mm a 1,5 mm de los bordes
    q, ins = 0.85, 1.5
    pdf.set_fill_color(*BLACK)
    for qx in (ox + sp + ins, ox + LW - ins - q):
        for qy in (oy + ins, oy + LH - ins - q):
            pdf.rect(qx, qy, q, q, style="F")

    x0, xr = ox + sp + 2.4, ox + LW - 2.9

    # Nombre (Geist Mono Medium, 7,2 pt, se reduce hasta caber en 32 mm)
    fs = 7.2
    while _w(pdf, nombre, "GM", fs) > 32 and fs > 3:
        fs -= 0.1
    pdf.set_text_color(*BLACK)
    pdf.set_font("GM", size=fs)
    pdf.text(x0, Y(20.5), nombre)

    # Color · género (Regular 4,6 pt, Stone Grey)
    sub = f"{color} · {genero}" if color and genero else (color or genero)
    if sub:
        pdf.set_text_color(*STONE)
        pdf.set_font("GR", size=4.6)
        pdf.text(x0, Y(17.9), sub)

    # Escala de tallas (Medium 5 pt); la actual en caja Black blue con texto blanco
    gap = 1.9
    while sum(_w(pdf, t, "GM", 5.0) for t in tallas) + gap * (len(tallas) - 1) > 22 and gap > 1.0:
        gap -= 0.1
    pdf.set_font("GM", size=5.0)
    x = x0
    for t in tallas:
        tw = pdf.get_string_width(t)
        if t == talla:
            pdf.set_fill_color(*BLACKBLUE)
            pdf.rect(x - 0.55, Y(13.85 + 2.45), tw + 1.1, 2.45, style="F")
            pdf.set_text_color(*WHITE)
        else:
            pdf.set_text_color(*STONE)
        pdf.text(x, Y(14.5), t)
        x += tw + gap

    # PVP: rótulo pequeño y precio (SemiBold 12,5 pt) alineados a la derecha
    pdf.set_text_color(*STONE)
    pdf.set_font("GR", size=3.8)
    pdf.text(xr - pdf.get_string_width("PVP"), Y(20.9), "PVP")
    pdf.set_text_color(*BLACK)
    pdf.set_font("GS", size=12.5)
    pdf.text(xr - pdf.get_string_width(pvp), Y(14.5), pvp)

    # Línea separadora (0,25 pt, Stone Grey)
    pdf.set_draw_color(*STONE)
    pdf.set_line_width(0.25 * PT)
    pdf.line(x0, Y(12.85), xr, Y(12.85))

    # EAN-13: módulo 0,30 mm, barras 7,4 mm, guardas bajan 2,4 mm; dígitos a 2,3 mm del borde inferior
    _codigo(pdf, e.gtin, x0 + 2.0, Y(4.6), 0.30, 7.4, 2.4)

    # Referencia · temporada en vertical junto al borde derecho (Regular 3,4 pt, Stone Grey)
    rx, ry = ox + LW - 1.6, Y(3.2)
    with pdf.rotation(90, x=rx, y=ry):
        pdf.set_text_color(*STONE)
        pdf.set_font("GR", size=3.4)
        pdf.text(rx, ry, f"{e.ref} · {e.temporada}" if e.temporada else e.ref)


def posiciones_a4() -> list:
    """Esquinas superiores izquierdas (mm) de las 44 etiquetas, por filas de izquierda a derecha."""
    return [(MX + k * LW, MY + r * LH) for r in range(ROWS) for k in range(COLS)]


def hoja_a4_pdf(e: Etiqueta, guias: bool = False) -> bytes:
    """Hoja A4 APLI 10558 con 44 etiquetas iguales. guias=True dibuja las líneas de corte (solo para pruebas)."""
    pdf = _PDF(format="A4")
    pdf.set_title(f"{e.ref} {e.nombre} {talla_etiqueta(e.talla)}")
    pdf.set_creator("RUMM etiquetas V2")
    pdf.add_page()
    for x, y in posiciones_a4():
        dibujar_etiqueta(pdf, x, y, e)
    if guias:
        pdf.set_draw_color(204, 204, 204)
        pdf.set_line_width(0.2 * PT)
        for k in range(COLS + 1):
            pdf.line(MX + k * LW, MY, MX + k * LW, A4H - MY)
        for r in range(ROWS + 1):
            pdf.line(MX, MY + r * LH, A4W - MX, MY + r * LH)
    return bytes(pdf.output())


def etiqueta_suelta_pdf(e: Etiqueta) -> bytes:
    """Una sola etiqueta a tamaño real (48,5 × 25,4 mm). Solo para vista previa: NO para imprimir en APLI."""
    pdf = _PDF(format=(LW, LH))
    pdf.add_page()
    dibujar_etiqueta(pdf, 0, 0, e)
    return bytes(pdf.output())


def muestrario_pdf(etiquetas: list) -> bytes:
    """Una etiqueta de cada (44 por hoja) para revisar el lote de un vistazo."""
    pdf = _PDF(format="A4")
    pos = posiciones_a4()
    for n, e in enumerate(etiquetas):
        if n % 44 == 0:
            pdf.add_page()
        x, y = pos[n % 44]
        dibujar_etiqueta(pdf, x, y, e)
    return bytes(pdf.output())


# ----------------------------------------------------------------------------- lote
def completar_escalas(etiquetas: list) -> list:
    """Rellena / rehace la escala de tallas de cada etiqueta con TODAS las tallas de su misma referencia.
    Regla RUMM: si se añade una talla a un modelo, hay que regenerar también las hojas de las demás tallas."""
    por_ref = {}
    for e in etiquetas:
        por_ref.setdefault(e.ref, []).append(e.talla)
        por_ref[e.ref] += list(e.tallas or [])
    for e in etiquetas:
        e.tallas = ordenar_tallas(por_ref[e.ref])
    return etiquetas


def carpeta_proveedor(nombre: str) -> str:
    n = " ".join(str(nombre or "").split())
    return re.sub(r'[\\/:*?"<>|]', "-", n) or "_SIN PROVEEDOR"


def generar_lote(etiquetas: list, muestrario: bool = True) -> tuple:
    """ZIP con una carpeta por proveedor y una hoja A4 por referencia y talla (<REF>_<TALLA>.pdf).
    Devuelve (bytes del zip, informe). Lanza ValueError con TODOS los errores si algún dato está mal."""
    errores, vistos = [], {}
    for e in etiquetas:
        for err in e.validar():
            errores.append(f"{e.ref} {e.talla}: {err}")
        clave = (carpeta_proveedor(e.proveedor), e.archivo)
        if clave in vistos:
            errores.append(f"Archivo repetido {clave[0]}/{clave[1]}")
        vistos[clave] = e
    gtins = {}
    for e in etiquetas:
        if e.gtin in gtins and gtins[e.gtin] != (e.ref, talla_etiqueta(e.talla)):
            errores.append(f"GTIN {e.gtin} repetido en {gtins[e.gtin]} y {(e.ref, e.talla)}")
        gtins[e.gtin] = (e.ref, talla_etiqueta(e.talla))
    if errores:
        raise ValueError("No se ha generado nada:\n- " + "\n- ".join(errores))
    buf = io.BytesIO()
    informe = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for e in etiquetas:
            ruta = f"{carpeta_proveedor(e.proveedor)}/{e.archivo}"
            z.writestr(ruta, hoja_a4_pdf(e))
            informe.append({"archivo": ruta, "ref": e.ref, "talla": talla_etiqueta(e.talla), "gtin": e.gtin,
                            "pvp": formato_pvp(e.pvp), "nombre": e.nombre})
        if muestrario and etiquetas:
            z.writestr("_MUESTRARIO (1 etiqueta de cada).pdf", muestrario_pdf(etiquetas))
        z.writestr("_LISTA.tsv", "archivo\tref\ttalla\tgtin\tpvp\tnombre\n" +
                   "\n".join("\t".join(str(r[k]) for k in ("archivo", "ref", "talla", "gtin", "pvp", "nombre")) for r in informe))
    return buf.getvalue(), informe


def desde_dict(d: dict) -> Etiqueta:
    campos = {k: d[k] for k in Etiqueta.__dataclass_fields__ if k in d}
    campos.setdefault("tallas", [d.get("talla")])
    return Etiqueta(**campos)


EJEMPLO = Etiqueta(ref="RUM988017", nombre="SHIRT EMBER", color="PINK", genero="MEN", talla="M",
                   tallas=["S", "M", "L", "XL"], pvp=50, gtin="8436625035684", proveedor="PROVEEDOR EJEMPLO S.L.")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--ejemplo":
        open(sys.argv[2], "wb").write(hoja_a4_pdf(EJEMPLO))
        print("Hoja de ejemplo:", sys.argv[2])
    elif len(sys.argv) == 3:
        datos = json.load(open(sys.argv[1], encoding="utf-8"))
        ets = completar_escalas([desde_dict(d) for d in datos])
        zb, inf = generar_lote(ets)
        open(sys.argv[2], "wb").write(zb)
        print(f"{len(inf)} hojas en {sys.argv[2]}")
    else:
        print(__doc__)
        sys.exit(1)
