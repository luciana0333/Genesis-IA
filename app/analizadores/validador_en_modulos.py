# -*- coding: utf-8 -*-
"""
Validador SQL Server dentro de cada módulo (usuaria, 22 nov.: opción B, pestañas «Buenas prácticas» y
«Validador SQL Server»).

Las reglas de cada módulo (buenas prácticas de la Caja) no cambian: esto solo agrega, aparte, lo que dice el
lector oficial de SQL Server (ScriptDom) sobre el mismo código.

Alcance por módulo:
- Procedimientos y Reportes: todo el validador (estructura, errores silenciosos y rendimiento): es código que se
  ejecuta.
- Tablas y Diccionarios: solo lo crítico (lo que haría fallar el script). Las sugerencias de consultas no aplican a
  un CREATE TABLE ni a un sp_addextendedproperty.

Cada cajita se valida por separado (el objeto, el diccionario, los índices) y la observación lleva su `seccion`,
para que «Ver en el código» marque la cajita correcta.

Lo que ya informa una buena práctica de la Caja no se repite en el validador (EQUIVALENTES).
"""

import re
from typing import Dict, List, Optional

from app.analizadores.firma_sql import fin_de_la_firma
from app.analizadores.scriptdom import LECTOR_SCRIPTDOM, validar_estructura
from app.modelos.hallazgo import Hallazgo, Severidad

COMPLETO = "completo"
ESTRUCTURA = "estructura"
# Scripts de datos (usuaria, 8 dic.): solo lo puntual que hace fallar el script (sintaxis, «;» que falta, INSERT con
# columnas y valores distintos, variable sin declarar…). Sin sugerencias de rendimiento (TOP sin ORDER BY, UNION sin
# ALL, etc.). A diferencia de Tablas y Diccionarios, aquí sí cuenta lo que falla al ejecutar: el script se ejecuta.
SOLO_CRITICOS = "script"
# Lo único no crítico que también se muestra en scripts (usuaria, 8 dic.: «solo añade lo de rollback sin validar»;
# 9 dic.: también la transacción fuera del TRY, que deja datos a medias).
TAMBIEN_EN_SCRIPTS = {"ROLLBACK_SIN_VALIDAR", "TRANSACCION_SIN_TRY", "VALUES_FILAS_DISTINTAS"}

# En Tablas y Diccionarios también se muestran, aunque no sean críticas (usuaria, 8 dic.: CREATE SCHEMA sin GO es
# medio, no crítico, pero sí debe salir).
VISIBLES_EN_ESTRUCTURA = {"CREATE_SCHEMA_EN_BLOQUE"}

# tipoRevision → alcance del validador.
ALCANCE = {
    "procedimiento_normal": COMPLETO,
    "script": SOLO_CRITICOS,      # pestaña «Script de datos» de Procedimientos
    "reporte": COMPLETO,
    "tabla_estructura": ESTRUCTURA,
    "tabla": ESTRUCTURA,          # diccionario de tabla
    "procedimiento": ESTRUCTURA,  # diccionario de procedimiento
    "funcion": ESTRUCTURA,        # diccionario de función
}

# Observación del validador → buenas prácticas de la Caja que ya dicen lo mismo (más estrictas): si alguna salió en
# la revisión, la del validador no se muestra. El SQL dinámico está prohibido en la Caja; el validador solo avisa
# cuando concatena un parámetro.
EQUIVALENTES = {
    "SQL_DINAMICO_CONCATENA_PARAMETRO": {"SQL_DINAMICO_PROHIBIDO"},
}

# Críticos que NO impiden crear el objeto: fallan recién al ejecutarlo. Son de Procedimientos y Reportes; en Tablas y
# Diccionarios no se muestran (usuaria, 7 dic.: «lo que es de procedimientos, solo procedimientos»; 62PSO2026_DD_PA
# mostraba «Texto unido a un número» del PA). Probado en su SQLEXPRESS: «'Linea: ' + ERROR_LINE()» crea el PA y falla
# al ejecutarlo (Msg 245); los demás críticos impiden crearlo (Msg 109, 205, 147, 1011, 137, 134, 135, 133, 239…).
SOLO_AL_EJECUTAR = {"TEXTO_MAS_NUMERO"}


def _cajitas(tipo: str, sql: str, diccionario: str, indices: str, esquema: str = "") -> List[tuple]:
    """(seccion, texto) de cada cajita que se valida; la principal no lleva sección."""
    cajitas = [(None, sql)]
    if tipo in ("tabla", "procedimiento", "funcion"):
        cajitas.append(("diccionario", diccionario))
    if tipo == "tabla_estructura":
        cajitas.append(("indices", indices))
        cajitas.append(("esquema", esquema))
    return [(seccion, texto) for seccion, texto in cajitas if (texto or "").strip()]


# --- Firma sola en Diccionarios (usuaria, 23 nov.) -------------------------------------------------------------------
_SIN_COMENTARIOS_NI_TEXTOS = re.compile(r"/\*[\s\S]*?(?:\*/|$)|--[^\n]*|'(?:[^']|'')*'?")
_GO = re.compile(r"^[ \t]*GO\b[ \t]*\d*[ \t]*$", re.IGNORECASE | re.MULTILINE)
_CUERPO_DE_FUNCION = re.compile(r"\b(?:BEGIN|RETURN)\b", re.IGNORECASE)
_CABECERA = re.compile(r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?(PROC(?:EDURE)?|FUNCTION)\b", re.IGNORECASE)


def _fin_de_la_firma(limpio: str, es_procedimiento: bool, desde: int, hasta: int) -> int:
    """Dónde termina la firma que empieza en `desde`: su AS, el GO que la cierra o, en una función escrita sin AS, el
    BEGIN o RETURN de su cuerpo; si no hay nada de eso, `hasta` (se pegó solo hasta los parámetros)."""
    separador = _GO.search(limpio, desde, hasta)
    if separador:
        hasta = separador.start()
    fin = fin_de_la_firma(limpio, desde, hasta)
    if not es_procedimiento:
        cuerpo = _CUERPO_DE_FUNCION.search(limpio, desde, hasta if fin is None else fin)
        fin = cuerpo.start() if cuerpo else fin
    return hasta if fin is None else fin


def _cuerpo_minimo(es_procedimiento: bool, firma_limpia: str) -> str:
    if es_procedimiento:
        return "\nAS\nRETURN"
    devuelve = re.search(r"\bRETURNS\s+(@\w+\s+)?(TABLE\b)?", firma_limpia, re.IGNORECASE)
    if not devuelve:
        return "\nRETURNS INT\nAS\nBEGIN\nRETURN NULL\nEND"
    if devuelve.group(1):  # RETURNS @t TABLE (…)
        return "\nAS\nBEGIN\nRETURN\nEND"
    if devuelve.group(2):  # RETURNS TABLE
        return "\nAS\nRETURN (SELECT 1 AS c)"
    return "\nAS\nBEGIN\nRETURN NULL\nEND"


def _ultima_linea(texto: str) -> int:
    return max(1, len(texto.rstrip().splitlines()))


def _partes_a_validar(tipo: str, texto: str) -> List[tuple]:
    """(a_validar, original, tope) de cada parte de la cajita del objeto.

    En Diccionarios solo importan el procedimiento (o la función) y sus parámetros (usuaria, 23 nov. y 11 dic.: «ignorar
    lo que sigue después»). Se puede pegar solo hasta los parámetros, hasta el AS, el objeto completo o uno cortado a
    medias, y varios juntos con o sin GO: cada firma se valida por separado, con un cuerpo mínimo agregado por dentro
    en lugar del suyo. Los errores de la firma (una coma, un tipo mal escrito) se siguen viendo; los del cuerpo son de
    Procedimientos y Reportes. Cada parte lleva delante tantos saltos de línea como líneas hay antes, así los números
    de línea son los de la cajita. `tope`: última línea de la parte (None si no se le agregó nada)."""
    entero = [(texto, texto, None)]
    if tipo not in ("procedimiento", "funcion"):
        return entero
    limpio = _SIN_COMENTARIOS_NI_TEXTOS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)
    cabeceras = list(_CABECERA.finditer(limpio))
    if not cabeceras:
        return entero
    limites = [c.start() for c in cabeceras[1:]] + [len(texto)]
    partes = []
    for numero, (cabecera, limite) in enumerate(zip(cabeceras, limites)):
        es_procedimiento = cabecera.group(1).upper().startswith("PROC")
        fin = _fin_de_la_firma(limpio, es_procedimiento, cabecera.end(), limite)
        desde = 0 if numero == 0 else cabecera.start()
        original = "\n" * texto.count("\n", 0, desde) + texto[desde:fin]
        firma = original.rstrip()
        if firma.endswith(";"):
            # «ALTER PROCEDURE x (@a INT);» pegado solo como firma: ese ; final no hace daño (usuaria, 23 nov.). Se
            # cambia por un espacio para no mover las columnas.
            firma = firma[:-1] + " "
        cuerpo = _cuerpo_minimo(es_procedimiento, limpio[cabecera.end():fin])
        partes.append((firma + cuerpo, original, _ultima_linea(original)))
    return partes


def validar_para_modulo(tipo: str, sql: str, diccionario: str = "", indices: str = "",
                        buenas_practicas: Optional[List[Hallazgo]] = None, esquema: str = "") -> Optional[Dict]:
    """
    {disponible, alcance, hallazgos} del validador para la revisión de un módulo, o
    {disponible: False, motivo} si esta PC no tiene ScriptDom. None si el tipo de revisión no lleva validador.
    """
    alcance = ALCANCE.get(tipo)
    if alcance is None:
        return None
    reglas_caja = {hallazgo.regla for hallazgo in buenas_practicas or []}
    hallazgos: List[Hallazgo] = []
    for seccion, texto in _cajitas(tipo, sql, diccionario, indices, esquema):
        partes = _partes_a_validar(tipo, texto) if seccion is None else [(texto, texto, None)]
        for a_validar, original, tope in partes:
            encontrados = validar_estructura(a_validar)
            if encontrados and tope and any(h.regla == "ERROR_SINTAXIS" and h.linea > tope for h in encontrados):
                # El error cae en el cuerpo agregado («cerca de 'AS'»): la firma de verdad está incompleta (un
                # paréntesis sin cerrar, una coma al final). El mensaje sin el cuerpo agregado es el que corresponde.
                encontrados = validar_estructura(original)
            if encontrados is None:
                estado = LECTOR_SCRIPTDOM.estado()
                return {"disponible": False, "alcance": alcance,
                        "motivo": estado.get("motivo") or "El Validador SQL Server no está disponible en esta PC."}
            for hallazgo in encontrados:
                if alcance == ESTRUCTURA and hallazgo.regla not in VISIBLES_EN_ESTRUCTURA and (
                        hallazgo.severidad != Severidad.CRITICO or hallazgo.regla in SOLO_AL_EJECUTAR):
                    continue
                if (alcance == SOLO_CRITICOS and hallazgo.severidad != Severidad.CRITICO
                        and hallazgo.regla not in TAMBIEN_EN_SCRIPTS):
                    continue
                if EQUIVALENTES.get(hallazgo.regla, set()) & reglas_caja:
                    continue
                if tope:
                    # Nunca más abajo de lo que se pegó.
                    hallazgo.linea = min(hallazgo.linea, tope)
                    if getattr(hallazgo, "lineas", None):
                        hallazgo.lineas = sorted({min(n, tope) for n in hallazgo.lineas})
                if seccion:
                    hallazgo.seccion = seccion
                hallazgos.append(hallazgo)
    return {"disponible": True, "alcance": alcance, "hallazgos": hallazgos}
