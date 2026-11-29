# -*- coding: utf-8 -*-
"""
Revisión de scripts de esquema (CREATE SCHEMA), dentro del módulo Tablas.

Un esquema llega pocas veces y es sencillo (CREATE SCHEMA PRODUCTOS; con o sin GO). La usuaria (29 nov. 2026)
pidió observar solo tres cosas:
  1. Que no consulte metadatos del sistema (sys.schemas, INFORMATION_SCHEMA…) para ver si ya existe.
  2. Que no use SQL dinámico (EXEC('CREATE SCHEMA …'), sp_executesql).
  3. Que, si abre una transacción, la cierre con COMMIT y tenga su ROLLBACK.
  4. (Baja) Punto y coma repetido «;;»: SQL Server lo acepta (lo probó en SQLEXPRESS), pero ensucia el código.
El nombre, el GO y lo demás no se observan.
"""

import re
from typing import List

from app.analizadores.punto_y_coma import REGLA as REGLA_PUNTO_Y_COMA, punto_y_coma_repetido
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.reglas.reglas_tablas import REGLAS_TABLAS

_COMENTARIOS = re.compile(r"--[^\n]*|/\*.*?\*/", re.DOTALL)
_CREA_ESQUEMA = re.compile(r"\bCREATE\s+SCHEMA\b", re.IGNORECASE)
# sys.sp_… / sys.xp_… son procedimientos del sistema (sys.sp_addextendedproperty documenta el esquema), no consultas
# a los metadatos: no cuentan (revisión a fondo, 29 nov.).
_METADATOS = re.compile(
    r"\b(?:sys\s*\.\s*(?![sx]p_)[A-Za-z_]\w*|INFORMATION_SCHEMA\s*\.\s*[A-Za-z_]\w*)", re.IGNORECASE)
_TEXTOS = re.compile(r"N?'(?:[^']|'')*'?")
# Línea «GO» (separador de lotes de SSMS), con un número opcional; los .sql de Windows terminan en \r\n.
_GO = re.compile(r"^[ \t]*GO(?:[ \t]+\d+)?[ \t]*;?[ \t]*\r?$", re.IGNORECASE | re.MULTILINE)
_SQL_DINAMICO = re.compile(r"\b(?:sp_executesql\b|EXEC(?:UTE)?\s*(?:\(\s*)?(?:N?'|@))", re.IGNORECASE)
_INICIO_TRANSACCION = re.compile(r"\bBEGIN\s+(?:DISTRIBUTED\s+)?TRAN(?:SACTION)?\b", re.IGNORECASE)
_COMMIT = re.compile(r"\bCOMMIT\b", re.IGNORECASE)
_ROLLBACK = re.compile(r"\bROLLBACK\b", re.IGNORECASE)


def _sin_comentarios(texto: str) -> str:
    """Cambia los comentarios por espacios (conserva los saltos de línea, así las líneas no se corren)."""
    return _COMENTARIOS.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto or "")


def tiene_esquema(texto_sql: str) -> bool:
    """¿El script crea un esquema? (también dentro de un EXEC('CREATE SCHEMA …'))."""
    return bool(_CREA_ESQUEMA.search(_sin_comentarios(texto_sql)))


def _tapar(texto: str, patron) -> str:
    return patron.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)


def _solo_lotes_del_esquema(limpio: str) -> str:
    """
    Si el esquema viene dentro del script de la tabla, las reglas de esquema miran solo el lote (entre GO) que crea
    el esquema: un sys.tables o un BEGIN TRAN de la tabla no son del esquema. Lo demás se tapa con espacios.
    """
    partes, inicio = [], 0
    for separador in list(_GO.finditer(limpio)) + [None]:
        fin = separador.start() if separador else len(limpio)
        lote = limpio[inicio:fin]
        partes.append(lote if _CREA_ESQUEMA.search(lote) else re.sub(r"[^\n]", " ", lote))
        if separador:
            partes.append(separador.group(0))
            inicio = separador.end()
    return "".join(partes)


def _linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


def _hallazgo(texto: str, posicion: int, regla: str, mensaje: str) -> Hallazgo:
    return Hallazgo(
        linea=_linea(texto, posicion),
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(REGLAS_TABLAS[regla].severidad),
        regla=regla,
        mensaje=mensaje,
    )


def verificar_esquema(texto_sql: str, seccion: str = None, con_punto_y_coma: bool = True,
                      solo_lotes_del_esquema: bool = False) -> List[Hallazgo]:
    """
    Con seccion='esquema', las líneas son de la cajita «Esquema» de Tablas (no del script de la tabla).
    Con solo_lotes_del_esquema (esquema dentro del script de la tabla), solo se mira el lote del CREATE SCHEMA.
    """
    limpio = _sin_comentarios(texto_sql)
    if solo_lotes_del_esquema:
        limpio = _solo_lotes_del_esquema(limpio)
    # Para la transacción, los textos no cuentan ('COMMIT' en un PRINT no cierra nada). Los metadatos sí se miran
    # dentro de los textos (un EXEC('… sys.schemas …') igual consulta los metadatos).
    sin_textos = _tapar(limpio, _TEXTOS)
    hallazgos: List[Hallazgo] = []

    metadatos = list(_METADATOS.finditer(limpio))
    if metadatos:
        objetos = sorted({re.sub(r"\s+", "", m.group(0)) for m in metadatos}, key=str.lower)
        hallazgos.append(_hallazgo(
            texto_sql, metadatos[0].start(), "ESQUEMA_METADATOS_SISTEMA",
            f"Se detectó una consulta a {', '.join(objetos)}, tabla interna de SQL Server, para validar el esquema. "
            "Retirar la consulta a las tablas internas, ya que el script no debe depender de los metadatos del motor.",
        ))

    dinamico = _SQL_DINAMICO.search(limpio)
    if dinamico:
        hallazgos.append(_hallazgo(
            texto_sql, dinamico.start(), "ESQUEMA_SQL_DINAMICO",
            "Se identificó SQL dinámico: el esquema se crea como texto con EXEC o sp_executesql. Crear el esquema "
            "directamente con CREATE SCHEMA, ya que el SQL dinámico es difícil de revisar.",
        ))

    inicios = list(_INICIO_TRANSACCION.finditer(sin_textos))
    if inicios:
        falta = []
        if len(_COMMIT.findall(sin_textos)) < len(inicios):
            falta.append("COMMIT")
        if not _ROLLBACK.search(sin_textos):
            falta.append("ROLLBACK")
        if falta == ["ROLLBACK"]:
            porque = ("si algo falla, la transacción queda abierta y deja la base bloqueada para los demás "
                      "usuarios")
            accion = "Añadir ROLLBACK en el CATCH"
        else:
            porque = "una transacción sin cerrar deja la base bloqueada para los demás usuarios"
            accion = f"Añadir {' y '.join(falta)}"
        if falta:
            hallazgos.append(_hallazgo(
                texto_sql, inicios[0].start(), "ESQUEMA_TRANSACCION_INCOMPLETA",
                f"Se detectó una transacción abierta con BEGIN TRANSACTION sin {' ni '.join(falta)}. {accion}, "
                f"ya que {porque}.",
            ))
    # Si el esquema viene dentro del script de la tabla, el «;;» ya lo revisa la tabla (una sola observación).
    if con_punto_y_coma:
        repetido = punto_y_coma_repetido(texto_sql, REGLAS_TABLAS[REGLA_PUNTO_Y_COMA].severidad)
        if repetido:
            hallazgos.append(repetido)

    if seccion:
        for hallazgo in hallazgos:
            hallazgo.seccion = seccion
    return hallazgos
