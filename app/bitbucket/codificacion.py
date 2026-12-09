# -*- coding: utf-8 -*-
"""
Convierte el archivo .sql que llega de Bitbucket (bytes) en texto, como lo haría un editor al abrirlo.

Los scripts de la Caja vienen en varias codificaciones: UTF-8, UTF-16 (SSMS) y Windows-1252 (ANSI, los antiguos).
La vista web de Bitbucket a veces los muestra como UTF-8 y las ñ y tildes salen dañadas («Ã±», «�»); por eso
Genesis nunca copia la página: trae el archivo original y reconoce su codificación (caso de la usuaria, 28 nov.).

Si el archivo de verdad trae caracteres dañados, se conservan tal cual para que la regla de caracteres dañados
los observe: aquí no se «arregla» nada.
"""

import codecs

from app.analizadores.saltos_linea import normalizar_saltos

_MARCAS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def _parece_utf16_sin_marca(datos: bytes) -> str:
    """UTF-16 sin marca: en un script SQL casi todo es ASCII, así que uno de cada dos bytes es cero."""
    muestra = datos[:4000]
    if len(muestra) < 4:
        return ""
    pares, impares = muestra[0::2], muestra[1::2]
    if impares.count(0) > len(impares) * 0.6 and pares.count(0) < len(pares) * 0.1:
        return "utf-16-le"
    if pares.count(0) > len(pares) * 0.6 and impares.count(0) < len(impares) * 0.1:
        return "utf-16-be"
    return ""


def decodificar(datos: bytes) -> tuple[str, str]:
    """Devuelve (texto, codificación usada), con los saltos solo «\r» pasados a «\n» (usuaria, 9 dic., PRB07)."""
    texto, codificacion = _decodificar(datos)
    return normalizar_saltos(texto), codificacion


def _decodificar(datos: bytes) -> tuple[str, str]:
    for marca, codificacion in _MARCAS:
        if datos.startswith(marca):
            return datos.decode(codificacion, errors="replace"), codificacion
    sin_marca = _parece_utf16_sin_marca(datos)
    if sin_marca:
        return datos.decode(sin_marca, errors="replace"), sin_marca
    try:
        return datos.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        # Windows-1252 deja 5 bytes sin definir (0x81, 0x8D, 0x8F, 0x90, 0x9D): se reemplazan por «�».
        return datos.decode("cp1252", errors="replace"), "cp1252"
