"""Retiro de datos de contacto e identificación de los textos que se publican.

Las normas y la matriz normativa son públicas, pero los encabezados y pies de página de las
normas traen correos y teléfonos, y algunas actas números de cédula. Nada de eso hace falta para
consultar el ICA, así que se reemplaza por una marca antes de publicar.
"""

from __future__ import annotations

import re

# Cualquier palabra con «@»: incluye correos deformados por el OCR («concejo@hotm.il.com»).
_CORREO = re.compile(r"[^\s\[\]]*@[^\s\[\]]+")
# Celulares: 10 dígitos que empiezan por 3. Se delimitan por «no hay otro dígito» y no por
# límite de palabra, porque el OCR suele pegarlos a letras («Cel.3103025240», «CeL3712867225»).
_CELULAR = re.compile(r"(?:\(?\+?57\)?\s*)?(?<!\d)3\d{2}[\s.-]?\d{3}[\s.-]?\d{4}(?!\d)")
# Fijos solo cuando los precede una etiqueta, para no confundirlos con números de normas.
_FIJO = re.compile(
    r"(?i)\b(tel[ée]fonos?|telefax|tel|fax|pbx|conmutador)(\.?\s*:?\s*)"
    r"(?:\(?\+?\d{1,3}\)?[\s.-]*)?\d[\d\s.-]{5,12}\d"
)
_DOCUMENTO = re.compile(
    r"(?i)\b(?:c\.\s?c\.|c[ée]dula(?: de ciudadan[íi]a)?)\s*(?:n[o°º]\.?\s*)?\d[\d.,]{5,}"
)


def anonimizar(texto: str) -> str:
    """Reemplaza correos, teléfonos y números de cédula por marcas entre corchetes."""
    texto = _CORREO.sub("[correo]", texto)
    texto = _DOCUMENTO.sub("[documento]", texto)
    texto = _FIJO.sub(r"\1\2[teléfono]", texto)
    return _CELULAR.sub("[teléfono]", texto)
