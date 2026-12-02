# -*- coding: utf-8 -*-
"""COLLATE no especificado en tabla temporal (compartido por Reportes y Procedimientos de negocio).

Toda columna de texto de una tabla temporal (#T) o de una variable de tabla (@T) debe declarar el
COLLATE de la empresa:

    DECLARE @Control TABLE (
        cControl VARCHAR(100),                                        <- se observa
        cNivel CHAR(1) COLLATE SQL_Latin1_General_CP1_CI_AS           <- correcto
    )
"""

import re
from typing import Callable, Dict, List, Optional, Tuple

_IDENTIFICADOR = r"(?:\[[^\]]+\]|[A-Za-z_][\w$#]*)"
_TIPOS_TEXTO = r"(?:N?VARCHAR|N?CHAR|TEXT|NTEXT)\b"
_TABLA = re.compile(
    r"\b(?:CREATE\s+TABLE\s+(#[A-Za-z_][\w$#]*)|DECLARE\s+(@[A-Za-z_]\w*)\s+(?:AS\s+)?TABLE)\s*\(",
    re.IGNORECASE,
)
_COLLATE = re.compile(r"\bCOLLATE\s+\w+", re.IGNORECASE)

# Texto de la usuaria (7 nov.), igual en Negocio y Reportes.
# «Uso de COLLATE DATABASE_DEFAULT»: texto de la usuaria (8 nov.), igual en Reportes y Negocio.
MENSAJE_COLLATE_DATABASE_DEFAULT = (
    "Se identificó el uso de COLLATE DATABASE_DEFAULT, que toma la intercalación predeterminada de la base de datos "
    "donde se ejecuta la consulta. Se recomienda utilizar el COLLATE correspondiente (SQL_Latin1_General_CP1_CI_AS), "
    "para evitar conflictos al comparar o combinar textos entre bases de datos con distintas intercalaciones."
)

ACCION_COLLATE_TEMPORAL = (
    "Se recomienda añadir el COLLATE correspondiente en las columnas de tipo texto de las tablas temporales. "
    "Por favor, revisar y aplicarlo donde corresponda."
)


def _contenido(texto: str, apertura: int) -> str:
    """Texto dentro del paréntesis que abre en `apertura`, respetando anidados y cadenas ('(')."""
    profundidad, en_cadena = 0, False
    for indice in range(apertura, len(texto)):
        caracter = texto[indice]
        if caracter == "'":
            en_cadena = not en_cadena
        elif en_cadena:
            continue
        elif caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad -= 1
            if profundidad == 0:
                return texto[apertura + 1:indice]
    return texto[apertura + 1:]


def _por_comas(contenido: str) -> List[Tuple[str, int]]:
    """Partes separadas por comas de primer nivel (fuera de paréntesis y cadenas), con su posición."""
    partes, inicio, profundidad, en_cadena = [], 0, 0, False
    for indice, caracter in enumerate(contenido):
        if caracter == "'":
            en_cadena = not en_cadena
        elif en_cadena:
            continue
        elif caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad -= 1
        elif caracter == "," and profundidad == 0:
            partes.append((contenido[inicio:indice], inicio))
            inicio = indice + 1
    partes.append((contenido[inicio:], inicio))
    return partes


def columnas_sin_collate_por_tabla(limpio: str) -> List[Tuple[str, str, List[Tuple[int, str]]]]:
    """Por cada #T o @T con columnas de texto sin COLLATE: (tipo de tabla, tabla, [(posición, columna)])."""
    resultado = []
    for match in _TABLA.finditer(limpio):
        tabla = match.group(1) or match.group(2)
        tipo_tabla = "la tabla temporal" if match.group(1) else "la variable de tabla"
        apertura = match.end() - 1
        columnas = []
        for definicion, desplazamiento in _por_comas(_contenido(limpio, apertura)):
            columna = re.match(rf"\s*({_IDENTIFICADOR})\s+{_TIPOS_TEXTO}", definicion, re.IGNORECASE)
            if not columna or _COLLATE.search(definicion):
                continue
            columnas.append((apertura + 1 + desplazamiento + columna.start(1), columna.group(1)))
        if columnas:
            resultado.append((tipo_tabla, tabla, columnas))
    return resultado


def hecho_por_tabla(tipo_tabla: str, tabla: str, columnas: List[str]) -> str:
    """El mismo mensaje, agrupado por tabla: «Las columnas de texto A, B y C de la tabla temporal #T no definen
    COLLATE» (con una sola columna, el texto de siempre)."""
    if len(columnas) == 1:
        return f"La columna de texto {columnas[0]} de {tipo_tabla} {tabla} no define COLLATE"
    lista = f"{', '.join(columnas[:-1])} y {columnas[-1]}"
    return f"Las columnas de texto {lista} de {tipo_tabla} {tabla} no definen COLLATE"


# Desde cuántas tablas la observación se muestra como tabla en la pantalla (igual en frontend/src/components/TablaColumnasSinCollate.jsx).
TABLAS_PARA_VER_EN_TABLA = 3


def collate_agrupado(limpio: str, linea_de: Callable[[int], int],
                     excluir: frozenset = frozenset()) -> Optional[Tuple[int, str, List[Dict], List[int]]]:
    """Una sola observación (Negocio y Reportes) con una viñeta por tabla y todas sus columnas sin COLLATE.

    Devuelve (posición, mensaje, grupos, líneas) o None. «grupos» permite a «Ver en el código» recorrer tabla
    por tabla, columna por columna. `linea_de` convierte una posición en su número de línea.
    """
    # `excluir`: tablas que no se comparan con nada (ej.: @T que solo recibe el resultado de un EXEC para descartarlo).
    por_tabla = [p for p in columnas_sin_collate_por_tabla(limpio) if p[1].lower() not in excluir]
    if not por_tabla:
        return None
    hechos = [hecho_por_tabla(tipo, tabla, [c for _, c in columnas]) for tipo, tabla, columnas in por_tabla]
    tipos = {tipo for tipo, _, _ in por_tabla}
    donde = ("tablas temporales" if tipos == {"la tabla temporal"} else
             "variables de tabla" if tipos == {"la variable de tabla"} else "tablas temporales y variables de tabla")
    if len(por_tabla) >= TABLAS_PARA_VER_EN_TABLA:
        # Desde 3 tablas, la pantalla lo muestra como tabla (Tabla | Columnas sin COLLATE; usuaria, 8 nov.).
        # El texto lleva el detalle igual, para copiarlo.
        detalle = "; ".join(f"{tabla}: {', '.join(c for _, c in columnas)}" for _, tabla, columnas in por_tabla)
        mensaje = (f"Se identificaron columnas de texto sin COLLATE en las siguientes {donde}: {detalle}. "
                   f"{ACCION_COLLATE_TEMPORAL}")
    elif len(hechos) == 1:
        mensaje = f"{hechos[0]}. {ACCION_COLLATE_TEMPORAL}"
    else:
        # 2 tablas: en el párrafo, sin repetir la frase (usuaria, 21 nov.).
        (_, tabla_a, columnas_a), (_, tabla_b, columnas_b) = por_tabla
        mensaje = (f"Se identificaron columnas de texto sin COLLATE en las {donde} "
                   f"{tabla_a} ({', '.join(c for _, c in columnas_a)}) y "
                   f"{tabla_b} ({', '.join(c for _, c in columnas_b)}). {ACCION_COLLATE_TEMPORAL}")
    grupos = [
        {"nombre": tabla, "tipo": "Tabla",
         "lineas": [linea_de(posicion) for posicion, _ in columnas],
         "etiquetas": [columna for _, columna in columnas]}
        for _, tabla, columnas in por_tabla
    ]
    return por_tabla[0][2][0][0], mensaje, grupos, [n for grupo in grupos for n in grupo["lineas"]]
