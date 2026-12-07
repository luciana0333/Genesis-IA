# -*- coding: utf-8 -*-
"""
Casos válidos que Procedimientos y Reportes no deben marcar (usuaria, 30 nov. y 1 dic.). Una sola copia para los dos
módulos: así una corrección de falso positivo llega a ambos.

- raiserror_informativo: RAISERROR con severidad 0–10 es un mensaje de avance (WITH NOWAIT), no un error.
- va_a_columna_json: la variable VARCHAR(MAX) se guarda en una columna JSON, XML o HTML.
- tablas_para_descartar: @T que solo recibe el resultado de un EXEC (INSERT INTO @T EXEC sp_generamovnro …).
- en_tabla_para_descartar: la posición está en la declaración de una de esas @T (su VARCHAR(MAX) no se observa).
"""

import re
from typing import List

from app.analizadores.variables_sin_uso import tablas_para_descartar_exec, variables_de_tabla_sin_uso


def argumentos_de_primer_nivel(contenido: str) -> List[str]:
    """«'msg', 0, 1, @cMes» → ['msg', '0', '1', '@cMes']: separa por comas fuera de paréntesis y de cadenas."""
    partes, profundidad, en_cadena, inicio = [], 0, False, 0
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
            partes.append(contenido[inicio:indice].strip())
            inicio = indice + 1
    partes.append(contenido[inicio:].strip())
    return partes


def _contenido_del_parentesis(texto: str, apertura: int) -> str:
    """Lo que hay dentro del paréntesis que abre en `apertura` (respeta anidados y cadenas)."""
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


def raiserror_informativo(limpio: str, despues: int) -> bool:
    """
    RAISERROR con severidad de 0 a 10: es un mensaje de avance, no un error (RAISERROR('OK %s', 0, 1, @cMes) WITH
    NOWAIT muestra el avance al momento). THROW no sirve para eso: siempre es un error y detiene la ejecución
    (usuaria, 30 nov., 215PSN2026_INSERT_HIST). `despues`: posición justo después de la palabra RAISERROR.
    """
    apertura = re.match(r"\s*\(", limpio[despues:])
    if not apertura:
        return False
    argumentos = argumentos_de_primer_nivel(_contenido_del_parentesis(limpio, despues + apertura.end() - 1))
    return len(argumentos) >= 2 and argumentos[1].isdigit() and int(argumentos[1]) <= 10


_COLUMNA_JSON_XML = re.compile(r"json|xml|html", re.IGNORECASE)


def va_a_columna_json(limpio: str, nombre: str) -> bool:
    """
    La variable se guarda en una columna JSON, XML o HTML: «INSERT INTO NETTRXJson (nIDLogTrx, cJSONInput) VALUES
    (@IDLogTrx, @cJSOINIn)» o «UPDATE … SET cJSONOutput = @cRptaJSON». Ahí VARCHAR(MAX) se justifica aunque el nombre
    de la variable no lo diga (usuaria, 1 dic.: @cJSOINIn, «JSON» mal escrito).
    """
    variable = re.escape(nombre)
    if re.search(rf"\b\w*(?:json|xml|html)\w*\s*=\s*{variable}(?![\w@#$])", limpio, re.IGNORECASE):
        return True
    for insert in re.finditer(r"\bINSERT\s+(?:INTO\s+)?[\w.\[\]#@]+\s*\(([^()]*)\)\s*VALUES\s*\(", limpio, re.IGNORECASE):
        valores = _contenido_del_parentesis(limpio, insert.end() - 1)
        for columna, valor in zip(argumentos_de_primer_nivel(insert.group(1)), argumentos_de_primer_nivel(valores)):
            if valor.lower() == nombre.lower() and _COLUMNA_JSON_XML.search(columna):
                return True
    return False


def tablas_para_descartar(limpio: str) -> frozenset:
    """@T que solo recibe el resultado de un EXEC para que no salga al cliente (ej.: INSERT INTO @Temp EXEC
    sp_generamovnro …; usuaria, 1 dic.): no es «sin uso» ni necesita COLLATE, porque nunca se lee ni se compara."""
    sin_uso = [variable for variable, _ in variables_de_tabla_sin_uso(limpio)]
    return frozenset(v.lower() for v in tablas_para_descartar_exec(limpio, sin_uso))


def en_tabla_para_descartar(limpio: str, posicion: int, descartes: frozenset) -> bool:
    """¿La posición está dentro de «DECLARE @T TABLE (…)» de una tabla que solo descarta el resultado de un EXEC?
    Su VARCHAR(MAX) no se observa: nunca se lee, y un tamaño corto podría hacer fallar el INSERT … EXEC (usuaria,
    7 dic., FP4 del 1 dic.: @Temp de sp_generamovnro en TIB.PA_Mov_Ins_RetiroCargoInmediataExt)."""
    if not descartes:
        return False
    for declaracion in re.finditer(r"\bDECLARE\s+(@\w+)\s+(?:AS\s+)?TABLE\s*\(", limpio, re.IGNORECASE):
        if declaracion.group(1).lower() not in descartes:
            continue
        inicio = declaracion.end() - 1
        fin = inicio + len(_contenido_del_parentesis(limpio, inicio)) + 1
        if inicio < posicion < fin:
            return True
    return False
