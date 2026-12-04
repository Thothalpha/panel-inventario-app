---
name: etiquetas-v2
description: Etiquetas de código de barras RUMM (diseño V2, hojas A4 APLI 10558) de productos del inventario de Holded
secciones: holded
---
# Etiquetas de código de barras RUMM V2

1. Identifica qué pide el usuario: códigos RUM (RUM988017), nombres de modelo (BLUE WAVE) o una colección (WAVE, FUJI).
   Si solo da una descripción vaga, búscalo antes con buscar_productos.
2. Llama a generar_etiquetas_v2 con solo_revisar=true y enseña una tabla corta: referencia, nombre en la etiqueta,
   color · género, PVP, tallas con EAN y lo que queda fuera. Señala:
   - los PVP con aviso (no salen redondos) y pregunta si son correctos;
   - las escalas de tallas que han cambiado desde el último lote (escala_anterior).
3. Cuando el usuario confirme (o si ya lo pidió todo claro), llama a generar_etiquetas_v2 sin solo_revisar, con los
   `ajustes` que haya pedido (nombre, color, género o PVP por referencia).
   - Por defecto se rehacen todas las tallas de una referencia cuya escala ha cambiado: la escala va impresa en
     cada etiqueta y las hojas antiguas ya no valen.
4. Responde con: número de hojas, proveedores (carpetas del ZIP), productos o tallas que han quedado fuera y por qué
   (sin código RUM en la descripción de Holded, sin código de barras, EAN no válido), escalas cambiadas (hay que
   reenviar esas hojas a fábrica) y el recordatorio de impresión.

Reglas:
- Nunca inventes ni completes un EAN. Si falta, se corrige en Holded (código de barras de la variante) y se vuelve a generar.
- El código RUM se lee de la descripción del producto en Holded; si falta, dilo así para que lo añadan allí.
- El PVP es con IVA (precio de Holded × 1,21). Si el usuario da otro PVP, pásalo en ajustes.
- Recordatorio fijo: imprimir al 100 % / tamaño real, sin «ajustar a página», en hojas APLI 10558; probar antes en
  papel normal a contraluz.
- Generar etiquetas no cambia nada en Holded.
