# -*- coding: utf-8 -*-
"""
«Punto y coma repetido» (;;): regla propia de buenas prácticas, no del validador (usuaria, 29 nov. 2026).

SQL Server acepta «;;» sin error (la usuaria lo probó en su SQLEXPRESS): el segundo punto y coma es una instrucción
vacía. Por eso no va en el Validador SQL Server, que muestra solo lo que SQL Server rechaza, sino como observación
baja en Tablas (tabla, índices y esquema) y en Procedimientos. Una sola observación con todas sus líneas.
"""

import re
from typing import Optional

from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad

REGLA = "PUNTO_Y_COMA_REPETIDO"

# Comentarios y textos ('…;;…') no cuentan: se tapan con espacios sin mover las posiciones ni las líneas.
_COMENTARIOS_Y_TEXTOS = re.compile(r"--[^\n]*|/\*.*?(?:\*/|$)|N?'(?:[^']|'')*'?", re.DOTALL)
_REPETIDO = re.compile(r";(?:\s*;)+")
# «…;  ;WITH cte AS» / «;THROW»: el ; delante de WITH o THROW es la costumbre correcta (Genesis incluso lo pide con
# PUNTO_Y_COMA_ANTES_DE_WITH), aunque la instrucción anterior ya termine en ;. No es un «;;» de tipeo (historial real).
_SEGUIDO_DE_WITH_O_THROW = re.compile(r"\s*(?:WITH|THROW)\b", re.IGNORECASE)


def _tapar(texto: str) -> str:
    return _COMENTARIOS_Y_TEXTOS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto or "")


def punto_y_coma_repetido(texto: str, severidad: str, seccion: Optional[str] = None) -> Optional[Hallazgo]:
    """La observación con todas las líneas que tienen «;;», o None si no hay."""
    tapado = _tapar(texto)
    repetidos = [m for m in _REPETIDO.finditer(tapado) if not _SEGUIDO_DE_WITH_O_THROW.match(tapado, m.end())]
    if not repetidos:
        return None
    lineas = sorted({texto.count("\n", 0, m.start()) + 1 for m in repetidos})
    hallazgo = Hallazgo(
        linea=lineas[0],
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(severidad),
        regla=REGLA,
        # Texto de la usuaria (29 nov.).
        mensaje=f"Se identificó el uso de dos puntos y coma consecutivos (;;) en "
                f"{'la línea' if len(lineas) == 1 else 'las líneas'} {', '.join(map(str, lineas))}. Se recomienda "
                f"mantener un solo punto y coma (;), ya que el segundo es innecesario.",
    )
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    if seccion:
        hallazgo.seccion = seccion
    return hallazgo
