# -*- coding: utf-8 -*-
"""
Revisión de funciones en el módulo Procedimientos (pestaña «Función»), según lo que pidió la usuaria (29 nov. 2026):

- Las mismas buenas prácticas de los procedimientos de negocio (SELECT *, NOLOCK, ;;, etc.).
- CREATE FUNCTION: el nombre empieza con FN_ (alta). En un ALTER no se pide.
- CREATE y ALTER: la función indica su esquema (alta).
- Desde 300 líneas de código la función es muy extensa: se recomienda evaluar un procedimiento (media).
- El encabezado se revisa igual que en los procedimientos (que exista, que esté completo y que nombre a la función).

Lo que SQL Server no deja tener a una función (transacciones, TRY…CATCH, #temporales) lo marca el Validador SQL Server.
"""

import re
from typing import List, Optional

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.analizadores.encabezado import (
    encabezado_observado, mensaje_nombre_encabezado_distinto, nombre_del_encabezado_distinto,
)
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.reglas.reglas_procedimientos_normales import REGLAS_PROCEDIMIENTOS_NORMALES

LINEAS_MUY_EXTENSA = 300

_COMENTARIOS = re.compile(r"/\*[\s\S]*?(?:\*/|$)|--[^\n]*")
_TEXTOS = re.compile(r"N?'(?:[^']|'')*'?")
_PARTE = r'(?:\[[^\]]+\]|"[^"]+"|[A-Za-z_][\w$#@]*)'
_FUNCION = re.compile(
    rf"\b(?P<accion>CREATE(?:\s+OR\s+ALTER)?|ALTER)\s+FUNCTION\s+(?P<nombre>{_PARTE}(?:\s*\.\s*{_PARTE}){{0,2}})",
    re.IGNORECASE)
_PROCEDIMIENTO = re.compile(r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\b", re.IGNORECASE)

# Lo propio de los procedimientos que no aplica a una función (por si alguna se activara con su código).
_SOLO_DE_PROCEDIMIENTOS = ("ENCABEZADO_PROCEDIMIENTO", "NOMBRE_ENCABEZADO_DISTINTO", "PROCEDIMIENTO_")


def _tapar(texto: str, patron) -> str:
    return patron.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto)


def _linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


def _hallazgo(texto: str, posicion: int, regla: str, mensaje: str) -> Hallazgo:
    return Hallazgo(
        linea=_linea(texto, posicion),
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(REGLAS_PROCEDIMIENTOS_NORMALES[regla].severidad),
        regla=regla,
        mensaje=mensaje,
    )


def es_funcion(texto_sql: str) -> bool:
    """¿El código crea o modifica una función (y no un procedimiento)?"""
    limpio = _tapar(_tapar(texto_sql or "", _COMENTARIOS), _TEXTOS)
    return bool(_FUNCION.search(limpio)) and not _PROCEDIMIENTO.search(limpio)


def _partes(nombre: str) -> List[str]:
    return [p.strip().strip('[]"') for p in re.split(r"\s*\.\s*", nombre.strip())]


def _validar_nombre(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for funcion in _FUNCION.finditer(limpio):
        partes = _partes(funcion.group("nombre"))
        nombre, escrito = partes[-1], re.sub(r"\s+", "", funcion.group("nombre"))
        es_create = funcion.group("accion").upper().startswith("CREATE")
        if es_create and not nombre.upper().startswith("FN_"):
            esquema = f"{partes[-2]}." if len(partes) > 1 else ""
            hallazgos.append(_hallazgo(
                texto, funcion.start("nombre"), "FUNCION_SIN_PREFIJO_FN",
                f"Se identificó que la función {escrito} no empieza con FN_. Nombrar la función con el prefijo FN_ "
                f"(ej.: {esquema}FN_{nombre}), ya que así se distingue de los demás objetos de la base.",
            ))
        if len(partes) < 2:
            hallazgos.append(_hallazgo(
                texto, funcion.start("nombre"), "FUNCION_SIN_ESQUEMA",
                f"Se identificó que la función {escrito} no indica su esquema. Indicar el esquema de la función "
                f"(ej.: dbo.{nombre}), ya que sin él SQL Server la crea en el esquema por defecto del usuario.",
            ))
    return hallazgos


def _validar_extension(texto: str, sin_comentarios: str) -> Optional[Hallazgo]:
    lineas = sum(1 for linea in sin_comentarios.splitlines() if linea.strip())
    if lineas < LINEAS_MUY_EXTENSA:
        return None
    inicio = _FUNCION.search(sin_comentarios)
    return _hallazgo(
        texto, inicio.start() if inicio else 0, "FUNCION_MUY_EXTENSA",
        f"Se identificó que la función tiene {lineas} líneas de código. Se recomienda evaluar convertirla en un "
        f"procedimiento, ya que una función tan extensa es difícil de mantener y se ejecuta dentro de cada consulta "
        f"que la usa.",
    )


def _validar_encabezado(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    observado = encabezado_observado(texto, limpio, funcion=True)
    if observado:
        hallazgos.append(_hallazgo(texto, observado[0], "ENCABEZADO_FUNCION", observado[1]))
    distinto = nombre_del_encabezado_distinto(texto, limpio, funcion=True)
    if distinto:
        posicion, del_encabezado, del_objeto = distinto
        hallazgos.append(_hallazgo(texto, posicion, "FUNCION_NOMBRE_ENCABEZADO_DISTINTO",
                                   mensaje_nombre_encabezado_distinto(del_encabezado, del_objeto, funcion=True)))
    return hallazgos


def _de_la_funcion(hallazgo: Hallazgo) -> Hallazgo:
    """Los textos heredados de Procedimientos dicen «procedimiento»: en una función dicen «función»."""
    hallazgo.mensaje = (hallazgo.mensaje.replace("dentro del procedimiento", "dentro de la función")
                        .replace("del procedimiento", "de la función").replace("el procedimiento", "la función")
                        .replace("un procedimiento", "una función").replace("Los procedimientos", "Las funciones"))
    return hallazgo


def verificar_funcion(texto_sql: str) -> List[Hallazgo]:
    texto = texto_sql or ""
    sin_comentarios = _tapar(texto, _COMENTARIOS)
    limpio = _tapar(sin_comentarios, _TEXTOS)
    hallazgos = [_de_la_funcion(h) for h in verificar_procedimiento_normal(texto)
                 if not h.regla.startswith(_SOLO_DE_PROCEDIMIENTOS)]
    hallazgos += _validar_nombre(texto, limpio)
    extensa = _validar_extension(texto, sin_comentarios)
    if extensa:
        hallazgos.append(extensa)
    hallazgos += _validar_encabezado(texto, limpio)
    return [h for h in hallazgos if REGLAS_PROCEDIMIENTOS_NORMALES[h.regla].activo]
