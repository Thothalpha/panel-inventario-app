"""Novedades de cada versión: se muestran una sola vez, en la primera apertura tras actualizar."""

from . import config

# De la más reciente a la más antigua. Cada punto, una frase pensada para quien usa la app (no para programadores).
NOVEDADES = [
    {"version": "0.7.2", "fecha": "2026-12-18", "titulo": "CSV por talla más simple", "puntos": [
        "«⬇ CSV por talla» exporta solo: producto, código RUMM, tipo, colección, talla, stock, vendidas 13 sem, "
        "previsión 30 d, cobertura, rotura y estado.",
    ]},
    {"version": "0.7.1", "fecha": "2026-12-18", "titulo": "Corrección de tipo", "puntos": [
        "WAVE AEROSPLIT también sale ya como chaqueta cortavientos (antes, como short).",
    ]},
    {"version": "0.7.0", "fecha": "2026-12-18", "titulo": "Productos de Holded por modelo, género y talla", "puntos": [
        "En Holded, la lista de productos agrupa cada modelo con sus versiones de hombre y mujer (p. ej. BLUE WAVE). "
        "Haz clic en la fila para desplegar el stock por talla de cada género y el detalle de cada talla.",
        "Etiquetas de tipo mejoradas: las camisetas de diseño ya no salen como «Otras prendas».",
        "Si una etiqueta no es correcta, «✎ Corregir etiqueta» en el desplegable permite cambiar el tipo, el género o el modelo. "
        "Se guarda en la app; Holded no se modifica.",
        "Nuevo filtro por género y columnas Modelo y Género en el CSV.",
        "Nuevo botón «⬇ CSV por talla»: una fila por talla con modelo, género, producto, tipo, colección, EAN, stock, "
        "ventas, previsión y estado (respeta los filtros).",
        "AEROSPLIT (BURGUNDY) ya sale como chaqueta cortavientos, no como short.",
    ]},
    {"version": "0.6.1", "fecha": "2026-12-04", "titulo": "Icono nuevo", "puntos": [
        "La app ya tiene su propio icono (el babuino de Thoth) en el Dock, Launchpad y la carpeta Aplicaciones, "
        "en lugar del logo de Python. Si aún ves el antiguo, cierra la app y vuelve a abrirla.",
    ]},
    {"version": "0.6.0", "fecha": "2026-12-04", "titulo": "Etiquetas RUMM V2 y exportar a CSV", "puntos": [
        "Holded: etiquetas de código de barras RUMM V2 listas para imprimir en hojas APLI 10558. En Productos, marca "
        "los productos (o filtra una colección) y pulsa «🏷 Etiquetas V2»; también desde el detalle de un producto.",
        "Antes de generar puedes revisar y corregir nombre, color, género, PVP y tallas, con vista previa de la etiqueta. "
        "Los códigos de barras salen de Holded y nunca se inventan: lo que no tiene EAN válido se queda fuera y se explica.",
        "Recibes un ZIP con una hoja por referencia y talla, en una carpeta por proveedor. Imprime al 100 % (tamaño real).",
        "Si la escala de tallas de un modelo cambia, la app lo avisa y rehace todas sus tallas.",
        "El asistente también las prepara: «hazme las etiquetas de la colección WAVE».",
        "Botón «⬇ CSV» en las tablas (productos, alertas, tallas, mayor demanda…) de Odoo y Holded: se guarda en "
        "Descargas listo para abrir en Excel.",
    ]},
    {"version": "0.5.0", "fecha": "2026-11-20", "titulo": "Documentos, Excel y skills en el asistente", "puntos": [
        "Adjunta Excel, CSV o PDF en el chat (clip 📎 junto al cuadro de texto): el asistente los lee y trabaja con ellos.",
        "Pide al asistente un Excel o un PDF, por ejemplo «hazme un Excel con el stock disponible de estas referencias, "
        "con nombre, stock y previsión a 30 días»: lo monta con los datos del panel y lo guardas en Descargas con un clic.",
        "También rellena tus plantillas: adjunta el Excel y dile qué poner en cada columna.",
        "Nueva sección «Documentos» en el Asistente con todo lo que has subido o generado.",
        "El asistente carga «skills» (guías de trabajo) según la tarea. Las ves y gestionas en Configuración.",
        "Se ha quitado la guía de uso; a partir de ahora verás esta ventana con las novedades tras cada actualización.",
    ]},
    {"version": "0.4.1", "fecha": "2026-11-20", "titulo": "Nombres de producto como en Odoo", "puntos": [
        "Los nombres de producto salen en tu idioma de Odoo (antes algunos aparecían con la traducción inglesa).",
    ]},
    {"version": "0.4.0", "fecha": "2026-11-18", "titulo": "Holded: tallas, colecciones y canales", "puntos": [
        "Stock, ventas y alertas por talla; colecciones y tipos de prenda; ventas por canal y devoluciones.",
    ]},
]


def _ver(v: str):
    return tuple(int(x) for x in str(v).lstrip("v").split(".")[:3] if x.isdigit())


def pending() -> dict:
    """Novedades que el usuario aún no ha visto (vacío en una instalación nueva o si ya las vio)."""
    st = config.load_app_state()
    seen = st.get("novedades_vistas")
    current = config.APP_VERSION
    if not seen:
        if not config.existing_install():
            # Instalación nueva: no hay «novedades»; se marca para avisar a partir de la próxima actualización
            config.save_app_state(novedades_vistas=current)
            return {"show": False, "current": current, "versions": []}
        seen = "0"
    versions = [n for n in NOVEDADES if _ver(seen) < _ver(n["version"]) <= _ver(current)]
    if not seen or seen == "0":
        versions = versions[:1]  # actualizando desde una versión sin este aviso: solo lo de esta versión
    return {"show": bool(versions), "current": current, "versions": versions}


def mark_seen():
    config.save_app_state(novedades_vistas=config.APP_VERSION)
