# -*- coding: utf-8 -*-
"""
Cliente de la API de Bitbucket Cloud: SOLO LECTURA.

- Solo hace GET. No existe ninguna función para crear, comentar, aprobar, editar ni borrar.
- Solo habla con https://api.bitbucket.org: cualquier otra dirección, incluso en una redirección, se rechaza, y así
  el token nunca sale hacia otro sitio.
- Las redirecciones dentro de api.bitbucket.org sí se siguen con la clave (la lista de archivos de un pull request
  redirige; PowerShell 5.1 pierde la clave ahí y daba 401 en la última línea de la prueba del 28 nov.).
"""

import base64
import json
import urllib.error
import urllib.request
from typing import Optional
from urllib.parse import quote, urlsplit

from app.bitbucket.credencial import Credencial

HOST_API = "api.bitbucket.org"
RAIZ_API = f"https://{HOST_API}/2.0"
TIEMPO_ESPERA = 30          # segundos por consulta
MAXIMO_BYTES = 5 * 1024 * 1024   # un .sql de más de 5 MB no se trae


class ErrorBitbucket(RuntimeError):
    """Fallo al leer de Bitbucket, con un mensaje para mostrar y el código HTTP si lo hubo."""

    def __init__(self, mensaje: str, estado: int = 0):
        super().__init__(mensaje)
        self.estado = estado


def _dentro_de_la_api(url: str) -> bool:
    partes = urlsplit(url)
    return partes.scheme == "https" and (partes.hostname or "").lower() == HOST_API and partes.port in (None, 443)


class _SoloRedireccionesDeLaApi(urllib.request.HTTPRedirectHandler):
    """Sigue una redirección solo si se queda en api.bitbucket.org; si no, corta (no se envía el token afuera)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _dentro_de_la_api(newurl):
            raise ErrorBitbucket("Bitbucket redirigió a otra dirección y Genesis no la siguió por seguridad.", code)
        nuevo = super().redirect_request(req, fp, code, msg, headers, newurl)
        if nuevo is not None and nuevo.get_method() != "GET":
            raise ErrorBitbucket("Bitbucket pidió otra operación que no es de lectura y Genesis no la hizo.", code)
        return nuevo


def ruta_api(*partes: str) -> str:
    """Arma una dirección de la API con cada parte codificada (una rama o un archivo pueden tener espacios o «/»)."""
    return "/".join([RAIZ_API, *(quote(parte, safe="/") for parte in partes)])


class ClienteBitbucket:
    def __init__(self, credencial: Credencial, abridor=None):
        par = f"{credencial.correo}:{credencial.token}".encode("utf-8")
        self._autorizacion = "Basic " + base64.b64encode(par).decode("ascii")
        self._abrir = abridor or urllib.request.build_opener(_SoloRedireccionesDeLaApi()).open

    def _leer(self, url: str, acepta: str) -> bytes:
        if not _dentro_de_la_api(url):
            raise ErrorBitbucket("Genesis solo consulta api.bitbucket.org.")
        pedido = urllib.request.Request(url, method="GET", headers={
            "Authorization": self._autorizacion, "Accept": acepta, "User-Agent": "Genesis-revisor-SQL"})
        try:
            with self._abrir(pedido, timeout=TIEMPO_ESPERA) as respuesta:
                datos = respuesta.read(MAXIMO_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise ErrorBitbucket(_mensaje_http(error.code), error.code) from None
        except ErrorBitbucket:
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            motivo = getattr(error, "reason", error)
            raise ErrorBitbucket(
                f"No se pudo conectar con Bitbucket ({motivo}). Revisa tu conexión o si la red de la Caja bloquea "
                "api.bitbucket.org.") from None
        if len(datos) > MAXIMO_BYTES:
            raise ErrorBitbucket("El archivo pesa más de 5 MB y no se trajo.", 413)
        return datos

    def json(self, url: str) -> dict:
        datos = self._leer(url, "application/json")
        try:
            return json.loads(datos.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ErrorBitbucket("Bitbucket respondió algo que no se pudo leer.") from None

    def paginas(self, url: str, maximo: int = 2000) -> list:
        """Une los resultados de todas las páginas (campo «next»), sin pasar de `maximo`."""
        valores: list = []
        siguiente: Optional[str] = url
        while siguiente and len(valores) < maximo:
            pagina = self.json(siguiente)
            valores.extend(pagina.get("values") or [])
            siguiente = pagina.get("next")
        return valores[:maximo]

    def archivo(self, url: str) -> bytes:
        """Contenido original del archivo, tal cual está guardado (sin pasar por la vista web)."""
        return self._leer(url, "*/*")


def _mensaje_http(codigo: int) -> str:
    if codigo == 401:
        return ("Bitbucket no reconoció el correo y el token guardados (error 401). Puede que el token haya vencido "
                "o que el correo no sea el de tu cuenta de Atlassian: crea un token nuevo y guárdalo otra vez.")
    if codigo == 403:
        return ("El token funciona, pero no tiene permiso para leer ese repositorio (error 403). Debe tener "
                "read:repository:bitbucket y read:pullrequest:bitbucket.")
    if codigo == 404:
        return ("Bitbucket no encontró ese pull request, rama o commit (error 404). Revisa el link o si tu cuenta "
                "tiene acceso a ese repositorio.")
    if codigo == 429:
        return "Bitbucket pidió esperar un momento por muchas consultas seguidas (error 429). Intenta en un minuto."
    if codigo >= 500:
        return f"Bitbucket tuvo un problema de su lado (error {codigo}). Intenta en unos minutos."
    return f"Bitbucket respondió con el error {codigo}."
