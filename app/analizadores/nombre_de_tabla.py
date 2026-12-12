# -*- coding: utf-8 -*-
"""
Cuándo dos nombres son la misma tabla, como lo entiende SQL Server en la Caja (usuaria, 11 dic., PRB11):
- sin distinguir mayúsculas (collation CI): DBCMACICACONSOL..X = dbCmacicaConsol..X;
- sin corchetes, comillas ni espacios: [dbo].[X] = dbo . X;
- el esquema por defecto es dbo: X = dbo.X, y Base..X = Base.dbo.X.
Se nombra con el esquema si alguna vez se escribió con él (dbo.ColocCalifProv antes que ColocCalifProv).
"""

import re
from typing import Iterable, List

_NOMBRE = re.compile(r"^[\w\[\]\"#@$.\s]+$")


def es_nombre(texto: str) -> bool:
    """Parece un nombre de objeto (y no una expresión como SUBSTRING(x, 1, 2))."""
    return bool(_NOMBRE.match(texto or ""))


def clave_de_tabla(nombre: str) -> str:
    limpio = re.sub(r"[\[\]\"\s]", "", nombre or "").casefold()
    limpio = re.sub(r"\.\.", ".dbo.", limpio)
    partes = limpio.split(".")
    if len(partes) == 2 and partes[0] == "dbo":
        return partes[1]
    return limpio


def _sin_corchetes(nombre: str) -> str:
    return re.sub(r"[\[\]\s]", "", nombre)


def tablas_unicas(nombres: Iterable[str]) -> List[str]:
    """Cada tabla una vez, en el orden en que aparece; con su esquema si alguna vez se escribió con él."""
    unicas = {}
    for nombre in nombres:
        escrito = _sin_corchetes(nombre)
        clave = clave_de_tabla(escrito)
        if clave not in unicas or ("." not in unicas[clave] and "." in escrito):
            unicas[clave] = escrito
    return list(unicas.values())
