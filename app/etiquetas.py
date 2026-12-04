"""Etiquetas de código de barras RUMM V2 a partir del inventario de Holded.

El dibujo y el lote (hojas A4 APLI 10558, ZIP por proveedor) están en etiquetas_v2.py, el generador que ya se usó en
producción con RUMM. Aquí se traducen los datos de Holded a etiquetas:

- referencia: código RUMM (RUM988017) que Holded guarda en la descripción del producto;
- GTIN: código de barras de cada variante (talla). Nunca se inventa ni se completa: sin EAN-13 válido, fuera;
- PVP con IVA: Holded guarda el precio sin IVA → precio × (1 + IVA), redondeado a euros si queda a menos de 5 cts;
- escala: todas las tallas del producto. Si la escala de una referencia cambia respecto al último lote, se avisa
  (y por defecto se rehacen todas sus tallas, porque la escala va impresa en cada etiqueta).

Solo lectura: generar etiquetas no escribe nada en Holded.
"""
from __future__ import annotations

import io
import re
from datetime import date

from . import config, etiquetas_v2 as ev2, files

ev2.RECURSOS = str(config.ROOT / "app" / "recursos_etiquetas")

IVA_DEFECTO = 21.0
TEMPORADA_DEFECTO = "SS27"
AVISO_IMPRESION = ("Imprime al 100 % (tamaño real, sin «ajustar a página») en hojas APLI 10558. "
                   "Prueba antes una hoja en papel normal a contraluz sobre una hoja APLI.")
_GENEROS = {"MEN": "MEN", "MAN": "MEN", "HOMBRE": "MEN", "WOMEN": "WOMEN", "WOMAN": "WOMEN", "MUJER": "WOMEN",
            "UNISEX": "UNISEX"}


class EtiquetasError(ValueError):
    pass


def _check_section():
    if config.section() != "holded":
        raise EtiquetasError("Las etiquetas RUMM solo están disponibles en la sección Holded")


# ----------------------------------------------------------------------------- datos de Holded → modelo
def separar_genero(nombre: str) -> tuple:
    """'BLUE WAVE WOMEN (4)' → ('BLUE WAVE', 'WOMEN'). Quita además un '(n)' final que añade alguna exportación."""
    n = " ".join(re.sub(r"\(\d+\)\s*$", "", str(nombre or "")).upper().split())
    parts = n.split(" ")
    if len(parts) > 1 and parts[-1] in _GENEROS:
        return " ".join(parts[:-1]), _GENEROS[parts[-1]]
    return n, ""


def pvp_con_iva(p: dict, v: dict | None = None, iva: float = IVA_DEFECTO) -> tuple:
    """(pvp, aviso). Usa el precio de la variante si tiene uno propio; si Holded ya da el total con impuestos,
    se aplica esa misma proporción; si no, el IVA por defecto (21 %)."""
    base = (v or {}).get("price") or p.get("price") or 0.0
    if base <= 0:
        return None, "Sin precio de venta en Holded"
    price, total = p.get("price") or 0.0, p.get("price_total") or 0.0
    ratio = total / price if price > 0 and total > price * 1.001 else 1 + iva / 100
    pvp = round(base * ratio, 2)
    if abs(pvp - round(pvp)) < 0.05:
        return int(round(pvp)), ""
    return pvp, f"El PVP calculado ({ev2.formato_pvp(pvp)}) no es un número redondo: revísalo"


def _talla_ok(size: str) -> bool:
    return bool(size) and not size.lower().startswith("variante")


def _proveedor(snap, pid) -> str:
    return ((snap.get("suppliers") or {}).get(pid) or {}).get("partner") or ""


def _escalas_previas() -> dict:
    return config.load_app_state().get("etiquetas_escalas") or {}


def temporada_guardada() -> str:
    return config.load_app_state().get("etiquetas_temporada") or TEMPORADA_DEFECTO


def modelo(snap: dict, pid: int, tallas: list | None = None) -> dict:
    """Todo lo que hace falta para las etiquetas de un producto, con lo que queda fuera y por qué."""
    p = snap["products"][pid]
    vlist = (snap.get("variants") or {}).get(pid) or []
    nombre, genero = separar_genero(p.get("name"))
    color = (p.get("color") or next((v.get("color") for v in vlist if v.get("color")), "") or "").upper()
    if color:
        nombre, color = ev2.separar_nombre(nombre, color, "")
    pvp, aviso_pvp = pvp_con_iva(p)
    if not vlist:  # producto sin tallas → talla única con el código de barras del producto
        vlist = [{"size": "Única", "barcode": p.get("barcode") or "", "price": 0.0}]
    escala = ev2.ordenar_tallas([v["size"] for v in vlist if _talla_ok(v.get("size"))])
    filtro = {ev2.talla_etiqueta(t) for t in tallas} if tallas else None
    filas, gtins = [], {}
    for v in vlist:
        t = ev2.talla_etiqueta(v.get("size")) if _talla_ok(v.get("size")) else ""
        gtin = v.get("barcode") or ""
        motivo = ""
        if not t:
            motivo = "La variante no tiene talla"
        elif not gtin:
            motivo = "Sin código de barras en Holded"
        elif not ev2.ean13_valido(gtin):
            motivo = f"Código de barras no válido como EAN-13 ({gtin})"
        elif gtin in gtins:
            motivo = f"Código de barras repetido con la talla {gtins[gtin]}"
        if gtin and not motivo:
            gtins[gtin] = t
        vp, vaviso = pvp_con_iva(p, v) if v.get("price") else (pvp, aviso_pvp)
        filas.append({"talla": t or v.get("size") or "?", "gtin": gtin, "pvp": vp, "aviso_pvp": vaviso,
                      "valida": not motivo, "motivo": motivo,
                      "incluir": not motivo and (filtro is None or t in filtro)})
    filas.sort(key=lambda f: (escala.index(f["talla"]) if f["talla"] in escala else 99, f["talla"]))
    ref = p.get("rumm_ref") or ""
    previa = _escalas_previas().get(ref)
    return {
        "pid": pid, "ref": ref, "sku": p.get("ref") or "", "producto": p.get("name") or "",
        "coleccion": p.get("family") or "", "nombre": nombre, "color": color, "genero": genero,
        "pvp": pvp, "aviso_pvp": aviso_pvp, "proveedor": _proveedor(snap, pid), "escala": escala,
        "escala_anterior": previa if previa and previa != escala else None,
        "tallas": filas,
        "motivo": ("Sin código RUM en la descripción del producto en Holded" if not ref else
                   "Ninguna talla tiene un código de barras válido" if not any(f["valida"] for f in filas) else ""),
    }


def buscar(snap: dict, refs=None, pids=None, coleccion=None) -> tuple:
    """(pids encontrados en el orden pedido, textos no encontrados). Acepta código RUM, SKU de Holded o nombre."""
    prods = snap["products"]
    out, missing = [], []
    for pid in pids or []:
        pid = int(pid)
        if pid in prods and pid not in out:
            out.append(pid)
    if coleccion:
        c = str(coleccion).strip().upper()
        found = [pid for pid, p in prods.items() if str(p.get("family") or "").upper() == c]
        if not found:
            missing.append(str(coleccion))
        out += [pid for pid in sorted(found, key=lambda x: prods[x].get("rumm_ref") or prods[x]["name"]) if pid not in out]
    vsku = {str(v.get("sku") or "").upper(): pid for pid, vl in (snap.get("variants") or {}).items() for v in vl}
    for r in refs or []:
        k = str(r or "").strip().upper()
        if not k:
            continue
        hit = next((pid for pid, p in prods.items() if k in (str(p.get("rumm_ref") or "").upper(),
                                                              str(p.get("ref") or "").upper())), None)
        hit = hit or vsku.get(k)
        # Por nombre: «BLUE WAVE» incluye BLUE WAVE MEN y BLUE WAVE WOMEN
        hits = [hit] if hit is not None else [
            pid for pid, p in prods.items()
            if k in (separar_genero(p["name"])[0], " ".join(re.sub(r"\(\d+\)\s*$", "", str(p["name"])).upper().split()))]
        if not hits:
            missing.append(str(r))
        out += [h for h in hits if h not in out]
    return out, missing


def preparar(snap: dict, refs=None, pids=None, coleccion=None, tallas=None) -> dict:
    _check_section()
    found, missing = buscar(snap, refs, pids, coleccion)
    if not found and not missing:
        raise EtiquetasError("Indica los productos (código RUM, SKU o nombre) o una colección")
    return {"modelos": [modelo(snap, pid, tallas) for pid in found], "no_encontrados": missing,
            "temporada": temporada_guardada(), "aviso": AVISO_IMPRESION}


# ----------------------------------------------------------------------------- generar
def _etiquetas(snap: dict, pedidos: list, temporada: str, regenerar_escala: bool) -> tuple:
    """Rehace cada modelo desde Holded (GTIN y tallas nunca vienen del navegador) y aplica solo los campos
    editables: nombre, color, género, PVP y qué tallas incluir."""
    ets, fuera, cambiadas, avisos = [], [], [], []
    for ped in pedidos:
        pid = int(ped.get("pid") or 0)
        if pid not in snap["products"]:
            fuera.append({"producto": str(ped.get("ref") or pid), "motivo": "No está en el inventario actual"})
            continue
        m = modelo(snap, pid)
        if m["motivo"]:
            fuera.append({"producto": m["producto"], "ref": m["ref"], "motivo": m["motivo"]})
            continue
        nombre = " ".join(str(ped.get("nombre", m["nombre"]) or "").upper().split())
        color = " ".join(str(ped.get("color", m["color"]) or "").upper().split())
        genero = " ".join(str(ped.get("genero", m["genero"]) or "").upper().split())
        pvp_txt = ped.get("pvp", m["pvp"])
        try:
            pvp = float(str(pvp_txt).replace("€", "").replace(",", ".").strip())
            if pvp <= 0:
                raise ValueError
        except (TypeError, ValueError):
            fuera.append({"producto": m["producto"], "ref": m["ref"], "motivo": f"PVP no válido: {pvp_txt!r}"})
            continue
        quiere = ped.get("tallas")
        quiere = {ev2.talla_etiqueta(t) for t in quiere} if quiere else None
        elegidas = [f for f in m["tallas"] if f["valida"] and (quiere is None or f["talla"] in quiere)]
        if m["escala_anterior"]:
            cambiadas.append({"ref": m["ref"], "antes": m["escala_anterior"], "ahora": m["escala"]})
            if regenerar_escala and quiere is not None:
                elegidas = [f for f in m["tallas"] if f["valida"]]
        for f in m["tallas"]:
            if not f["valida"] and (quiere is None or f["talla"] in quiere):
                fuera.append({"producto": m["producto"], "ref": m["ref"], "talla": f["talla"], "motivo": f["motivo"]})
        if not elegidas:
            continue
        pvp_ok = int(pvp) if pvp == int(pvp) else round(pvp, 2)
        for f in elegidas:
            vp = f["pvp"] if f["pvp"] not in (None, m["pvp"]) else pvp_ok  # precio propio de la talla
            ets.append(ev2.Etiqueta(ref=m["ref"], nombre=nombre, color=color, genero=genero, talla=f["talla"],
                                    tallas=list(m["escala"]), pvp=vp, gtin=f["gtin"], proveedor=m["proveedor"],
                                    temporada=temporada))
        if m["aviso_pvp"] and ped.get("pvp") in (None, m["pvp"]):
            avisos.append(f"{m['ref']}: {m['aviso_pvp']}")
    return ets, fuera, cambiadas, avisos


def generar(snap: dict, pedidos: list, temporada: str = None, regenerar_escala: bool = True,
            nombre: str = None, origin: str = "etiquetas") -> dict:
    """ZIP de hojas A4 (una por referencia y talla, carpeta por proveedor) registrado en Documentos."""
    _check_section()
    temporada = " ".join(str(temporada or temporada_guardada()).upper().split())[:12]
    ets, fuera, cambiadas, avisos = _etiquetas(snap, pedidos, temporada, regenerar_escala)
    if not ets:
        raise EtiquetasError("No hay ninguna etiqueta que generar" +
                             (": " + "; ".join(f"{x.get('ref') or x['producto']} {x.get('talla', '')} — {x['motivo']}".replace("  ", " ")
                                               for x in fuera[:8]) if fuera else ""))
    try:
        zb, informe = ev2.generar_lote(ets)
    except ValueError as e:
        raise EtiquetasError(str(e))
    refs = list(dict.fromkeys(e.ref for e in ets))
    if not nombre:
        cols = {snap["products"][int(p["pid"])].get("family") for p in pedidos if int(p.get("pid") or 0) in snap["products"]}
        cols.discard(None); cols.discard("")
        desc = next(iter(cols)) if len(cols) == 1 and len(refs) > 3 else (" ".join(refs[:3]) + (" y más" if len(refs) > 3 else ""))
        nombre = f"Etiquetas V2 {desc} ({date.today():%d-%m})"
    item = files._register("generado", files.safe_name(nombre, ".zip"), src_bytes=zb, origin=origin)
    st = config.load_app_state()
    esc = dict(st.get("etiquetas_escalas") or {})
    for e in ets:
        esc[e.ref] = list(e.tallas)
    config.save_app_state(etiquetas_escalas=esc, etiquetas_temporada=temporada)
    return {"file": {k: item[k] for k in ("id", "name", "type", "size", "summary")},
            "hojas": len(informe), "referencias": len(refs),
            "proveedores": sorted({ev2.carpeta_proveedor(e.proveedor) for e in ets}),
            "fuera": fuera, "escalas_cambiadas": cambiadas, "avisos": avisos, "aviso": AVISO_IMPRESION,
            "lista": [{k: r[k] for k in ("ref", "talla", "gtin", "pvp")} for r in informe]}


def vista_previa_png(snap: dict, ped: dict, temporada: str = None, escala: float = 12.0) -> bytes:
    """PNG de una etiqueta tal como saldrá (con las ediciones), para verla en pantalla. Nunca para imprimir."""
    _check_section()
    temporada = " ".join(str(temporada or temporada_guardada()).upper().split())[:12]
    ets, fuera, _, _ = _etiquetas(snap, [ped], temporada, False)
    if not ets:
        raise EtiquetasError(fuera[0]["motivo"] if fuera else "Nada que mostrar")
    e = ets[min(len(ets) // 2, len(ets) - 1)]
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(ev2.etiqueta_suelta_pdf(e))
    try:
        img = doc[0].render(scale=escala).to_pil()
    finally:
        doc.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
