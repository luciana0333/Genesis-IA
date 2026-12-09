# -*- coding: utf-8 -*-
"""Dónde termina la firma de un procedimiento: el AS que abre su cuerpo.

Se comparte entre el diccionario (parámetros reales), el prefijo de los parámetros, el validador de firmas y la firma
que Bitbucket manda a Diccionarios. Antes cada uno cortaba en el primer «AS» y un parámetro escrito
«@cCtaCod AS VARCHAR(18)» (válido en SQL Server, sin paréntesis) dejaba fuera a todos los que venían después
(9 dic., pruebas de calidad: «5 parámetros documentados no existen», crítico).

El texto se recibe ya «limpio»: comentarios y textos entre comillas tapados con espacios, con las mismas posiciones.
"""

import re
from typing import Optional

_PIEZA = re.compile(r"[()]|@\w+|[A-Za-z_]\w*")


def fin_de_la_firma(limpio: str, desde: int = 0, hasta: Optional[int] = None) -> Optional[int]:
    """
    Posición del AS que abre el cuerpo (fuera de paréntesis), buscando entre `desde` y `hasta`; None si no hay.
    No cuentan el AS del tipo de un parámetro (@nMonto AS INT) ni el de EXECUTE AS en el WITH.
    """
    profundidad, anterior = 0, ""
    for pieza in _PIEZA.finditer(limpio, desde, len(limpio) if hasta is None else hasta):
        texto = pieza.group(0)
        if texto == "(":
            profundidad += 1
        elif texto == ")":
            profundidad -= 1
        elif (profundidad <= 0 and texto.upper() == "AS"
              and not anterior.startswith("@") and anterior.upper() not in ("EXECUTE", "EXEC")):
            return pieza.start()
        anterior = texto
    return None
