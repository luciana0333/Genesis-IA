# -*- coding: utf-8 -*-
"""
Interpreta el link de Bitbucket que pegan en Genesis: pull request, rama o commit.

Es la misma lectura que hace la pantalla (frontend/src/features/bitbucket/enlace.js); el backend la repite
porque nunca confía en lo que llega del navegador. Solo interpreta el texto: no se conecta a nada.
"""

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import unquote, urlsplit

# Espacios de trabajo de Bitbucket que Genesis puede leer. Solo el de la Caja.
ESPACIOS_PERMITIDOS = frozenset({"cajaica"})

_HOST = re.compile(r"^(?:www\.)?bitbucket\.org$", re.IGNORECASE)
_HASH_COMMIT = re.compile(r"^[0-9a-f]{7,40}$", re.IGNORECASE)
# Nombres de espacio y repositorio en Bitbucket: letras, números, guion, guion bajo y punto.
_NOMBRE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
# Ramas: sin espacios ni caracteres de control, sin «..» (no puede salir de la ruta de la API).
_RAMA = re.compile(r"^[^\s~^:?*\[\\]{1,250}$")


class EnlaceInvalido(ValueError):
    """El link no es de un pull request, rama o commit de Bitbucket que Genesis pueda leer."""


@dataclass(frozen=True)
class Enlace:
    tipo: str          # 'pr' | 'rama' | 'commit'
    espacio: str
    repositorio: str
    referencia: str    # número del PR, nombre de la rama o hash del commit
    enlace: str        # link limpio, para mostrarlo


def leer_enlace(texto: Optional[str]) -> Enlace:
    limpio = (texto or "").strip()
    if not limpio:
        raise EnlaceInvalido("Pega el link del pull request, la rama o el commit.")
    if not re.match(r"^https?://", limpio, re.IGNORECASE):
        limpio = f"https://{limpio}"
    try:
        url = urlsplit(limpio)
    except ValueError as exc:
        raise EnlaceInvalido("El texto pegado no es un link válido.") from exc
    if not _HOST.match(url.hostname or ""):
        raise EnlaceInvalido("El link no es de Bitbucket: debe empezar con https://bitbucket.org/.")

    partes = [unquote(parte) for parte in url.path.split("/") if parte]
    if len(partes) < 2:
        raise EnlaceInvalido("Falta el repositorio en el link (bitbucket.org/espacio/repositorio/…).")
    espacio, repositorio, *resto = partes
    if not (_NOMBRE.match(espacio) and _NOMBRE.match(repositorio)):
        raise EnlaceInvalido("El nombre del espacio o del repositorio no es válido.")
    if espacio.lower() not in ESPACIOS_PERMITIDOS:
        raise EnlaceInvalido("Genesis solo lee repositorios del espacio de la Caja (bitbucket.org/cajaica/…).")

    base = f"https://bitbucket.org/{espacio}/{repositorio}"
    seccion, detalle = (resto[0], resto[1:]) if resto else ("", [])

    if seccion == "pull-requests" and detalle and detalle[0].isdigit():
        return Enlace("pr", espacio, repositorio, detalle[0], f"{base}/pull-requests/{detalle[0]}")
    if seccion == "commits" and detalle and _HASH_COMMIT.match(detalle[0]):
        referencia = detalle[0].lower()
        return Enlace("commit", espacio, repositorio, referencia, f"{base}/commits/{referencia}")
    # El nombre de una rama puede tener barras (feature/60PSO2026-…): es todo lo que sigue a /branch/.
    if seccion == "branch" and detalle:
        rama = "/".join(detalle)
        if not _RAMA.match(rama) or ".." in rama:
            raise EnlaceInvalido("El nombre de la rama no es válido.")
        return Enlace("rama", espacio, repositorio, rama, f"{base}/branch/{rama}")
    raise EnlaceInvalido("El link debe ser de un pull request, una rama o un commit del repositorio.")
