# -*- coding: utf-8 -*-
"""
Lee un pull request, una rama o un commit de Bitbucket y devuelve sus .sql clasificados, listos para la pestaña
Bitbucket (contrato en frontend/src/features/bitbucket/archivos.js).

Lee en caliente: los archivos se traen a memoria solo para esta respuesta; no se guarda nada en la PC.
Solo lectura: únicamente consulta (GET) la API de Bitbucket.
"""

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from app.bitbucket.clasificador import clasificar
from app.bitbucket.cliente import ClienteBitbucket, ErrorBitbucket, ruta_api
from app.bitbucket.codificacion import decodificar
from app.bitbucket.enlace import ESPACIOS_PERMITIDOS, Enlace

MAXIMO_ARCHIVOS_SQL = 150
_LECTORES_EN_PARALELO = 6
_ESTADOS = {"added": "agregado", "removed": "eliminado", "modified": "modificado", "renamed": "renombrado"}


def _repo(espacio: str, repositorio: str, *resto: str) -> str:
    return ruta_api("repositories", espacio, repositorio, *resto)


def _nombre_autor(datos: Optional[dict]) -> Optional[str]:
    if not datos:
        return None
    usuario = datos.get("user") or {}
    nombre = usuario.get("display_name") or datos.get("display_name") or datos.get("raw") or ""
    nombre = re.sub(r"\s*<[^>]*>\s*$", "", nombre).strip()  # «Nombre <correo>» → «Nombre»
    return nombre or None


def _cambios_de_pull_request(cliente: ClienteBitbucket, enlace: Enlace):
    pr = cliente.json(_repo(enlace.espacio, enlace.repositorio, "pullrequests", enlace.referencia))
    fuente = pr.get("source") or {}
    commit = (fuente.get("commit") or {}).get("hash")
    if not commit:
        raise ErrorBitbucket("El pull request no tiene un commit de origen que se pueda leer.")
    # Un pull request puede venir de una copia del repositorio (fork): los archivos se leen de ahí.
    repositorio = ((fuente.get("repository") or {}).get("full_name") or "").split("/")
    espacio, nombre = (repositorio if len(repositorio) == 2 else (enlace.espacio, enlace.repositorio))
    if espacio.lower() not in ESPACIOS_PERMITIDOS:
        raise ErrorBitbucket("El pull request viene de un repositorio fuera del espacio de la Caja y no se lee.")
    diferencias = cliente.paginas(_repo(enlace.espacio, enlace.repositorio, "pullrequests", enlace.referencia,
                                        "diffstat") + "?pagelen=500")
    datos = {"titulo": pr.get("title"), "autor": _nombre_autor(pr.get("author"))}
    return diferencias, (espacio, nombre, commit), datos


def _cambios_de_commit(cliente: ClienteBitbucket, enlace: Enlace):
    info = cliente.json(_repo(enlace.espacio, enlace.repositorio, "commit", enlace.referencia))
    commit = info.get("hash") or enlace.referencia
    diferencias = cliente.paginas(_repo(enlace.espacio, enlace.repositorio, "diffstat", commit) + "?pagelen=500")
    mensaje = (info.get("message") or "").strip().splitlines()
    datos = {"titulo": mensaje[0] if mensaje else None, "autor": _nombre_autor(info.get("author"))}
    return diferencias, (enlace.espacio, enlace.repositorio, commit), datos


def _cambios_de_rama(cliente: ClienteBitbucket, enlace: Enlace):
    """Lo que cambió en la rama respecto a la rama principal del repositorio (desde donde se separó)."""
    repo = cliente.json(_repo(enlace.espacio, enlace.repositorio))
    principal = (repo.get("mainbranch") or {}).get("name")
    if not principal:
        raise ErrorBitbucket("El repositorio no tiene una rama principal para comparar.")
    if principal == enlace.referencia:
        raise ErrorBitbucket(f"«{principal}» es la rama principal: pega el link del pull request o del commit.")
    rama = cliente.json(_repo(enlace.espacio, enlace.repositorio, "refs", "branches", enlace.referencia))
    base = cliente.json(_repo(enlace.espacio, enlace.repositorio, "refs", "branches", principal))
    commit = (rama.get("target") or {}).get("hash")
    commit_base = (base.get("target") or {}).get("hash")
    if not (commit and commit_base):
        raise ErrorBitbucket("No se pudo ubicar el último commit de la rama.")
    diferencias = cliente.paginas(_repo(enlace.espacio, enlace.repositorio, "diffstat", f"{commit}..{commit_base}")
                                  + "?pagelen=500")
    datos = {"titulo": f"Cambios de la rama frente a {principal}",
             "autor": _nombre_autor((rama.get("target") or {}).get("author"))}
    return diferencias, (enlace.espacio, enlace.repositorio, commit), datos


_LECTORES = {"pr": _cambios_de_pull_request, "commit": _cambios_de_commit, "rama": _cambios_de_rama}


def _archivos_sql(diferencias: list) -> list[dict]:
    archivos = []
    for diferencia in diferencias:
        estado = _ESTADOS.get(diferencia.get("status"), "modificado")
        actual = (diferencia.get("new") or {}).get("path")
        anterior = (diferencia.get("old") or {}).get("path")
        ruta = anterior if estado == "eliminado" else (actual or anterior)
        if ruta and ruta.lower().endswith(".sql"):
            archivos.append({"ruta": ruta, "estado": estado})
    return archivos


def leer_cambio(enlace: Enlace, cliente: ClienteBitbucket) -> dict:
    diferencias, (espacio, repositorio, commit), datos = _LECTORES[enlace.tipo](cliente, enlace)
    archivos = _archivos_sql(diferencias)
    if len(archivos) > MAXIMO_ARCHIVOS_SQL:
        raise ErrorBitbucket(f"El cambio tiene {len(archivos)} archivos .sql; Genesis lee hasta "
                             f"{MAXIMO_ARCHIVOS_SQL} por vez. Pide el link de un pull request o commit más pequeño.")

    def contenido(archivo: dict) -> str:
        if archivo["estado"] == "eliminado":
            return ""
        texto, _ = decodificar(cliente.archivo(_repo(espacio, repositorio, "src", commit, archivo["ruta"])))
        return texto

    with ThreadPoolExecutor(max_workers=_LECTORES_EN_PARALELO) as lectores:
        contenidos = list(lectores.map(contenido, archivos))

    leidos = [{"id": f"a{numero}", **archivo, "contenido": texto}
              for numero, (archivo, texto) in enumerate(zip(archivos, contenidos), start=1)]
    return {
        "origen": {"tipo": enlace.tipo, "espacio": enlace.espacio, "repositorio": enlace.repositorio,
                   "referencia": enlace.referencia, "enlace": enlace.enlace, **datos},
        "archivos": clasificar(leidos),
    }
