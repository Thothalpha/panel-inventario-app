"""Clasificación de productos de Holded: tipo, género y modelo, con correcciones manuales.

Holded (RUMM) no tiene categorías ni género: se deducen del nombre, el SKU y la descripción.
- Género: «MEN/MAN/HOMBRE» → Hombre, «WOMEN/WOMAN/MUJER» → Mujer, «UNISEX» → Unisex; los accesorios son Unisex.
- Modelo: el nombre sin las palabras de género ni «(copia)». «BLUE WAVE MEN» y «BLUE WAVE WOMEN» → «BLUE WAVE».
  Si un modelo tiene versión de mujer y otra sin género, esa otra es la de hombre («Stain» + «Stain women»).
Las correcciones que hace el usuario en la app se guardan en DATA_DIR/holded/clasificacion.json (por id de Holded)
y tienen prioridad. Holded no se modifica nunca.
"""

import json
import re
import threading

from . import config

GENEROS = ("Hombre", "Mujer", "Unisex")
ACCESORIOS = {"Calcetines", "Gorras", "Gafas", "Hidratación", "Cinturones"}
_W_MUJER = {"women", "woman", "womens", "wome", "mujer", "mujeres", "female", "lady", "ladies"}
_W_HOMBRE = {"men", "man", "mens", "hombre", "hombres", "male"}
_W_UNISEX = {"unisex"}
_W_QUITAR = _W_MUJER | _W_HOMBRE | _W_UNISEX | {"copia", "copy"}
_lock = threading.Lock()


def _tokens(s) -> list:
    return [t for t in re.split(r"[^0-9a-záéíóúñü']+", str(s or "").lower()) if t]


def _genero_en(texto) -> str:
    tk = set(_tokens(texto))
    found = [g for g, ws in (("Mujer", _W_MUJER), ("Hombre", _W_HOMBRE), ("Unisex", _W_UNISEX)) if tk & ws]
    return found[0] if len(found) == 1 else ""


def detect_gender(name, sku="", description="", tipo="") -> str:
    """Género deducido; "" si no hay pistas (se completa luego por pareja de modelo)."""
    if tipo in ACCESORIOS:
        return "Unisex"
    for texto in (name, sku):
        g = _genero_en(texto)
        if g:
            return g
    # La guía de tallas de la descripción dice «Camiseta técnica hombre/mujer»
    desc = re.sub(r"<[^>]+>", " ", str(description or ""))
    return _genero_en(desc)


def model_name(name) -> str:
    """Nombre del modelo para mostrar: el nombre sin género, «(copia)» ni contadores «(4)»."""
    s = re.sub(r"\(\s*\d+\s*\)", " ", str(name or ""))
    s = re.sub(r"\(\s*cop(ia|y)\s*\)", " ", s, flags=re.I)
    words = [w for w in re.split(r"(\s+|\s*-\s*|_)", s) if w and w.strip(" -_")]
    kept = [w for w in words if not (set(_tokens(w)) and set(_tokens(w)) <= _W_QUITAR)]
    out = " ".join(w.strip() for w in kept).strip(" -_")
    return re.sub(r"\s+", " ", out) or str(name or "").strip()


def model_key(name) -> str:
    return re.sub(r"[\W_]+", " ", model_name(name).upper()).strip()


# ----------------------------------------------------------------------------- correcciones del usuario
def _file():
    return config.section_dir("holded") / "clasificacion.json"


def load_overrides() -> dict:
    try:
        d = json.loads(_file().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_override(holded_id: str, tipo: str | None = None, genero: str | None = None, modelo: str | None = None) -> dict:
    """Guarda (o borra, con valores vacíos) la corrección de un producto. Devuelve la corrección resultante."""
    hid = str(holded_id or "").strip()
    if not hid:
        raise ValueError("Falta el producto")
    if genero and genero not in GENEROS:
        raise ValueError(f"Género no válido: {genero}")
    clean = lambda v: re.sub(r"\s+", " ", str(v or "")).strip()[:60]
    with _lock:
        d = load_overrides()
        cur = d.get(hid, {})
        for k, v in (("tipo", tipo), ("genero", genero), ("modelo", modelo)):
            if v is None:
                continue
            if clean(v):
                cur[k] = clean(v)
            else:
                cur.pop(k, None)
        if cur:
            d[hid] = cur
        else:
            d.pop(hid, None)
        f = _file()
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
    return cur


def apply(rows: dict, products: dict, overrides: dict) -> None:
    """Rellena categ / gender / model en las filas calculadas a partir de lo deducido y las correcciones."""
    for pid, r in rows.items():
        p = products.get(pid) or {}
        if "gender_auto" not in p:      # no es Holded (Odoo o demo): nada que hacer
            continue
        ov = overrides.get(p.get("holded_id") or "", {})
        r["holded_id"] = p.get("holded_id") or ""
        r["categ_auto"] = r["categ"]
        r["categ"] = ov.get("tipo") or r["categ"]
        r["model"] = ov.get("modelo") or p.get("model_auto") or r["name"]
        r["model_key"] = model_key(r["model"])
        g = ov.get("genero") or (p.get("gender_auto") or "")
        if not ov.get("genero") and r["categ"] in ACCESORIOS:
            g = "Unisex"
        r["gender"] = g
        r["gender_inferred"] = False
        r["overrides"] = ov
    # Pareja hombre/mujer: el producto sin género de un modelo que tiene versión de mujer es el de hombre
    by_model = {}
    for r in rows.values():
        if "model_key" in r:
            by_model.setdefault(r["model_key"], []).append(r)
    for group in by_model.values():
        genders = {r["gender"] for r in group}
        if "Mujer" in genders and "Hombre" not in genders:
            for r in group:
                if not r["gender"]:
                    r["gender"], r["gender_inferred"] = "Hombre", True
