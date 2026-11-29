# -*- coding: utf-8 -*-
"""
Lee el correo y el token de Bitbucket desde el Administrador de credenciales de Windows.

El token nunca va en el código, en un archivo ni en el navegador. Se guarda una sola vez en la PC con:

    cmdkey /generic:Genesis-Bitbucket /user:correo@cajaica.pe /pass

(Windows pide la contraseña sin mostrarla: ahí se pega el token). Genesis solo lo lee; nunca lo escribe, lo
muestra ni lo envía a otro sitio que no sea api.bitbucket.org.
"""

import ctypes
import os
from dataclasses import dataclass
from typing import Optional

NOMBRE_CREDENCIAL = "Genesis-Bitbucket"
COMANDO_GUARDAR = f"cmdkey /generic:{NOMBRE_CREDENCIAL} /user:tucorreo@cajaica.pe /pass"


@dataclass(frozen=True)
class Credencial:
    correo: str
    token: str

    def __repr__(self) -> str:  # que nunca salga el token en un log o en un error
        return f"Credencial(correo={self.correo!r}, token=***)"


class SinCredencial(RuntimeError):
    """La PC no tiene guardado el token de Bitbucket para Genesis (o no se puede usar)."""

    def __init__(self, mensaje: str, falta_token: bool = False):
        super().__init__(mensaje)
        # True: solo falta guardarlo; la pantalla muestra el aviso con el comando para copiar.
        self.falta_token = falta_token


def _leer_de_windows(nombre: str) -> Optional[Credencial]:
    from ctypes import wintypes

    class _FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    class _CREDENTIALW(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR), ("LastWritten", _FILETIME), ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
        ]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.POINTER(ctypes.POINTER(_CREDENTIALW))]
    advapi32.CredReadW.restype = wintypes.BOOL
    advapi32.CredFree.argtypes = [ctypes.c_void_p]

    puntero = ctypes.POINTER(_CREDENTIALW)()
    if not advapi32.CredReadW(nombre, 1, 0, ctypes.byref(puntero)):  # 1 = CRED_TYPE_GENERIC
        return None
    try:
        cred = puntero.contents
        crudo = ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize)
        # cmdkey guarda la contraseña en UTF-16; otras herramientas, en UTF-8.
        try:
            token = crudo.decode("utf-16-le") if b"\x00" in crudo else crudo.decode("utf-8")
        except UnicodeDecodeError:
            token = crudo.decode("utf-8", errors="ignore")
        return Credencial((cred.UserName or "").strip(), token.strip().strip("\x00"))
    finally:
        advapi32.CredFree(puntero)


def leer_credencial() -> Credencial:
    if os.name != "nt":
        raise SinCredencial("La conexión con Bitbucket por ahora solo funciona en Windows.")
    credencial = _leer_de_windows(NOMBRE_CREDENCIAL)
    if credencial is None or not credencial.token:
        raise SinCredencial(
            "Esta PC no tiene guardado el token de Bitbucket para Genesis. Guárdalo una sola vez en PowerShell con: "
            f"{COMANDO_GUARDAR} (Windows te pide la contraseña: ahí pegas el token).", falta_token=True)
    if "@" not in credencial.correo:
        raise SinCredencial(
            "El usuario guardado para Genesis-Bitbucket no es un correo. Vuelve a guardarlo con tu correo de "
            f"Atlassian: {COMANDO_GUARDAR}")
    return credencial
