# -*- coding: utf-8 -*-
"""
Transacción del script del diccionario (usuaria, 11 dic.): si usa BEGIN TRANSACTION, tiene que tener su COMMIT y su
ROLLBACK. Sin COMMIT, la transacción queda abierta y las descripciones no se confirman; sin ROLLBACK, si algo falla
queda abierta y bloquea las tablas. Si el script no usa transacción, no se observa nada (decisión de la usuaria: la
transacción es de los desarrolladores). Se comparte entre el diccionario de procedimientos, funciones y tablas.

Cada BEGIN TRANSACTION se cierra con el COMMIT que lo sigue; el ROLLBACK (en el CATCH) puede venir después del
COMMIT. Cada bloque TRY/CATCH (hasta su END CATCH) se revisa con lo suyo: varios bloques seguidos no se mezclan. Un
GO en medio de la transacción ya lo marca la sintaxis.
"""

import re
from typing import List, Tuple

_COMENTARIOS = re.compile(r"/\*[\s\S]*?(?:\*/|$)|--[^\n]*")
_TEXTOS = re.compile(r"N?'(?:[^']|'')*'")
_PIEZAS = re.compile(
    r"\b(?P<begin>BEGIN\s+(?:DISTRIBUTED\s+)?TRAN(?:SACTION)?)\b"
    r"|\b(?P<commit>COMMIT)\b|\b(?P<rollback>ROLLBACK)\b"
    r"|\b(?P<fin>END\s+CATCH)\b",
    re.IGNORECASE,
)


def _tapar(texto: str, patron) -> str:
    return patron.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)


def transacciones_incompletas(texto: str) -> List[Tuple[int, List[str]]]:
    """[(línea del BEGIN TRANSACTION, lo que le falta: «COMMIT» y/o «ROLLBACK»)]."""
    sin_comentarios = _tapar(texto or "", _COMENTARIOS)
    if sin_comentarios.count("'") % 2:
        return []  # una comilla sin cerrar: ya lo dice la sintaxis, y lo demás no se puede leer bien
    limpio = _tapar(sin_comentarios, _TEXTOS)
    piezas = [(m.lastgroup, m.start()) for m in _PIEZAS.finditer(limpio)]
    grupos: List[dict] = []
    for tipo, posicion in piezas:
        abierto = (grupos[-1] if grupos and not grupos[-1]["cerrado"] and grupos[-1]["commits"] < grupos[-1]["begins"]
                   else None)
        if tipo == "fin":
            if grupos:
                grupos[-1]["cerrado"] = True
        elif tipo == "begin":
            if abierto:
                abierto["begins"] += 1  # transacción anidada: se cierra con todos sus COMMIT
            else:
                grupos.append({"linea": limpio.count("\n", 0, posicion) + 1, "begins": 1, "commits": 0, "rollbacks": 0,
                               "cerrado": False})
        elif grupos and not grupos[-1]["cerrado"]:
            grupos[-1]["commits" if tipo == "commit" else "rollbacks"] += 1
    incompletas = []
    for grupo in grupos:
        faltan = ([] if grupo["commits"] >= grupo["begins"] else ["COMMIT"]) + ([] if grupo["rollbacks"] else ["ROLLBACK"])
        if faltan:
            incompletas.append((grupo["linea"], faltan))
    return incompletas


_POR_QUE = {
    ("COMMIT",): "ya que sin el COMMIT la transacción queda abierta, bloquea las tablas y las descripciones no se guardan",
    ("ROLLBACK",): "ya que si algo falla la transacción queda abierta y bloquea las tablas",
    ("COMMIT", "ROLLBACK"): "ya que sin ellos la transacción queda abierta, bloquea las tablas y las descripciones no "
                            "se guardan",
}


def mensaje_transaccion(incompletas: List[Tuple[int, List[str]]]) -> str:
    """Una sola observación para todo el script."""
    faltan = sorted({f for _, suyas in incompletas for f in suyas})
    que = " ni ".join(faltan)
    if len(incompletas) == 1:
        problema = f"Se identificó que el script del diccionario abre una transacción (BEGIN TRANSACTION) sin {que}."
    else:
        detalle = "; ".join(f"línea {linea}: sin {' ni '.join(suyas)}" for linea, suyas in incompletas)
        problema = (f"Se identificaron {len(incompletas)} transacciones (BEGIN TRANSACTION) incompletas en el script "
                    f"del diccionario: {detalle}.")
    return (f"{problema} Se recomienda cerrar cada transacción con COMMIT al terminar y con ROLLBACK en el CATCH, "
            f"{_POR_QUE[tuple(faltan)]}.")
