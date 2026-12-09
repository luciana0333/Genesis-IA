# -*- coding: utf-8 -*-
"""Lector oficial de T-SQL de Microsoft (ScriptDom), el mismo que usan SSMS y Visual Studio.

Genesis no instala nada: usa la DLL de ScriptDom que ya trae SSMS (o una copia indicada en la
variable GENESIS_SCRIPTDOM) y la carga desde PowerShell 5.1, que viene en todo Windows. El código
se lee en esta PC; no se conecta a ninguna base de datos.

PowerShell tarda 1-2 s en abrir: se abre una sola vez y queda esperando. Cada pedido es una línea
con el SQL en base64 y cada respuesta, una línea JSON. Se lanza con -EncodedCommand (no es un
archivo .ps1, así que no depende de la política de scripts del equipo).

Si la DLL no está o PowerShell no responde, Genesis sigue igual que siempre: la validación dice
que no está disponible y no se rompe nada.
"""

from __future__ import annotations

import base64
import glob
import json
import os
import queue
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Dict, List, Optional

from app.analizadores.comentario_sin_apertura import (
    encabezado_sin_abrir, linea_de, lineas_del_encabezado, mensaje_comentario_sin_apertura,
)
from app.analizadores.scriptdom_mensajes import (
    MENSAJES, consulta_de_nulos, consulta_de_tipos, es_formato_de_fecha_corto, lineas_del_hecho, mensaje_agrupado, mensaje_hecho,
    grupos_dato_cortado, grupos_isnull_validar, mensaje_drop_temporal_inexistente, mensaje_isnull_validar_partes, mensaje_pista_sin_with, mensaje_varchar_sin_tamano_entero,
    mensaje_varchar_sin_tamano_fecha, severidad,
)
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad

DLL = "Microsoft.SqlServer.TransactSql.ScriptDom.dll"
# Producción de la Caja usa SQL Server 2022: se lee con su versión (TSql160Parser), así también se
# marca lo que solo existe en versiones más nuevas.
LECTOR = "TSql160Parser"
VERSION_SQL = "SQL Server 2022"
ESPERA_INICIO_S = 60
# Revisor sobre el árbol de ScriptDom (C#), para lo que es sintaxis válida pero SQL Server rechaza.
REVISOR = Path(__file__).with_name("scriptdom_revisor.cs")
ESPERA_PEDIDO_S = 20

# Dónde suele estar la DLL: SSMS 18 a 22 y las herramientas de SQL Server (DacFx).
_UBICACIONES = (
    r"C:\Program Files*\Microsoft SQL Server Management Studio*\**\{dll}",
    r"C:\Program Files*\Microsoft SQL Server\*\DAC\bin\{dll}",
)

_PROGRAMA = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
try {
  $ensamblado = [System.Reflection.Assembly]::LoadFrom($env:GENESIS_SCRIPTDOM_DLL)
  $tipo = $ensamblado.GetType('Microsoft.SqlServer.TransactSql.ScriptDom.' + $env:GENESIS_SCRIPTDOM_LECTOR)
  if ($tipo -eq $null) { throw 'La versión de ScriptDom no trae el lector ' + $env:GENESIS_SCRIPTDOM_LECTOR }
  # Revisor sobre el árbol (C#): se compila una vez. Si no se puede, sigue solo la sintaxis.
  $revisor = $true
  $motivoRevisor = ''
  try {
    $referencias = @($env:GENESIS_SCRIPTDOM_DLL, 'System.Core')
    $netstandard = Join-Path ([System.Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'netstandard.dll'
    if (Test-Path $netstandard) { $referencias += $netstandard }
    Add-Type -TypeDefinition ([System.IO.File]::ReadAllText($env:GENESIS_SCRIPTDOM_REVISOR)) -ReferencedAssemblies $referencias
  } catch {
    $revisor = $false
    $motivoRevisor = $_.Exception.Message
  }
  [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @{ listo = $true; version = $ensamblado.GetName().Version.ToString(); revisor = $revisor; motivoRevisor = $motivoRevisor }))
} catch {
  [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @{ listo = $false; error = $_.Exception.Message }))
  exit
}
while ($true) {
  $pedido = [Console]::In.ReadLine()
  if ($pedido -eq $null) { break }
  try {
    $sql = [System.Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($pedido))
    $lector = [Activator]::CreateInstance($tipo, @($true))
    $errores = $null
    $arbol = $lector.Parse((New-Object System.IO.StringReader($sql)), [ref]$errores)
    $lista = New-Object System.Collections.ArrayList
    foreach ($e in $errores) { $null = $lista.Add(@{ numero = $e.Number; linea = $e.Line; columna = $e.Column; mensaje = $e.Message }) }
    # Con errores de sintaxis el árbol está incompleto: primero se corrige la sintaxis.
    $hechos = @()
    if ($revisor -and $lista.Count -eq 0) { $hechos = @([GenesisRevisor]::Revisar($arbol)) }
    [Console]::Out.WriteLine((ConvertTo-Json -Compress -Depth 5 -InputObject @{ errores = $lista.ToArray(); hechos = $hechos }))
  } catch {
    [Console]::Out.WriteLine((ConvertTo-Json -Compress -InputObject @{ fallo = $_.Exception.Message }))
  }
}
"""


def buscar_dll() -> Optional[Path]:
    """La DLL indicada en GENESIS_SCRIPTDOM o la primera que se encuentre en SSMS / SQL Server."""
    propia = os.environ.get("GENESIS_SCRIPTDOM")
    if propia and Path(propia).is_file():
        return Path(propia)
    for patron in _UBICACIONES:
        encontradas = sorted(glob.glob(patron.format(dll=DLL), recursive=True), reverse=True)
        if encontradas:
            return Path(encontradas[0])
    return None


class _LectorScriptDom:
    """Un solo PowerShell abierto con ScriptDom cargado, compartido por todos los pedidos."""

    def __init__(self) -> None:
        self._candado = threading.Lock()
        self._proceso: Optional[subprocess.Popen] = None
        self._salida: "queue.Queue[str]" = queue.Queue()
        self._estado: Dict = {"disponible": False, "motivo": "Aún no se ha iniciado."}

    def _iniciar(self) -> None:
        if sys.platform != "win32":
            self._estado = {"disponible": False, "motivo": "ScriptDom solo funciona en Windows."}
            return
        dll = buscar_dll()
        if dll is None:
            self._estado = {
                "disponible": False,
                "motivo": "No se encontró ScriptDom en esta PC (viene con SQL Server Management Studio).",
            }
            return
        comando = base64.b64encode(_PROGRAMA.encode("utf-16-le")).decode("ascii")
        entorno = {**os.environ, "GENESIS_SCRIPTDOM_DLL": str(dll), "GENESIS_SCRIPTDOM_LECTOR": LECTOR,
                   "GENESIS_SCRIPTDOM_REVISOR": str(REVISOR)}
        try:
            self._proceso = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-EncodedCommand", comando],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=entorno,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            self._estado = {"disponible": False, "motivo": f"No se pudo abrir PowerShell: {exc}"}
            return
        self._salida = queue.Queue()
        threading.Thread(target=self._leer_salida, args=(self._proceso, self._salida), daemon=True).start()
        inicio = self._respuesta(ESPERA_INICIO_S)
        if not inicio or not inicio.get("listo"):
            motivo = (inicio or {}).get("error") or "PowerShell no respondió al cargar ScriptDom."
            self._cerrar()
            self._estado = {"disponible": False, "motivo": motivo, "dll": str(dll)}
            return
        self._estado = {
            "disponible": True, "dll": str(dll), "version": inicio.get("version"), "lector": VERSION_SQL,
            "revisor": bool(inicio.get("revisor")), "motivoRevisor": inicio.get("motivoRevisor") or None,
        }

    @staticmethod
    def _leer_salida(proceso: subprocess.Popen, salida: "queue.Queue[str]") -> None:
        for linea in iter(proceso.stdout.readline, b""):
            salida.put(linea.decode("utf-8", errors="replace").strip())

    def _respuesta(self, espera: float) -> Optional[Dict]:
        try:
            return json.loads(self._salida.get(timeout=espera))
        except (queue.Empty, json.JSONDecodeError):
            return None

    def _cerrar(self) -> None:
        if self._proceso is not None:
            try:
                self._proceso.kill()
            except OSError:
                pass
        self._proceso = None

    def _activo(self) -> bool:
        return self._proceso is not None and self._proceso.poll() is None

    def estado(self) -> Dict:
        with self._candado:
            if not self._activo():
                self._iniciar()
            return dict(self._estado)

    def leer(self, sql: str) -> Optional[Dict[str, List[Dict]]]:
        """
        {errores: [{numero, linea, columna, mensaje}], hechos: [{tipo, linea, ...}]} de ScriptDom; None si
        no está disponible. Los hechos solo se revisan cuando no hay errores de sintaxis.
        """
        with self._candado:
            if not self._activo():
                self._iniciar()
            if not self._activo():
                return None
            try:
                self._proceso.stdin.write(base64.b64encode(sql.encode("utf-8")) + b"\n")
                self._proceso.stdin.flush()
            except OSError:
                self._cerrar()
                return None
            respuesta = self._respuesta(ESPERA_PEDIDO_S)
            if respuesta is None or "errores" not in respuesta:
                # Sin respuesta (o un fallo inesperado): se reinicia en el próximo pedido.
                self._cerrar()
                return None
            return {"errores": _lista(respuesta.get("errores")), "hechos": _lista(respuesta.get("hechos"))}

    def errores_de_sintaxis(self, sql: str) -> Optional[List[Dict]]:
        """[{numero, linea, columna, mensaje}] de SQL Server; None si ScriptDom no está disponible."""
        lectura = self.leer(sql)
        return None if lectura is None else lectura["errores"]


def _lista(valor) -> List[Dict]:
    # ConvertTo-Json de PowerShell 5.1 escribe una lista de un solo elemento como el elemento.
    if not valor:
        return []
    return [valor] if isinstance(valor, dict) else list(valor)


LECTOR_SCRIPTDOM = _LectorScriptDom()

# Observaciones que traen la consulta para validar si las columnas aceptan NULL.
def mensaje_del_tipo(tipo: str, hechos: List[Dict]) -> Optional[str]:
    """Texto de la observación de un tipo con todos sus casos (el mismo que muestra la pantalla)."""
    if tipo == "VARCHAR_SIN_TAMANO_FECHA":
        return mensaje_varchar_sin_tamano_fecha(hechos)
    if tipo == "VARCHAR_SIN_TAMANO_ENTERO":
        return mensaje_varchar_sin_tamano_entero(hechos)
    if tipo == "ISNULL_VALIDAR_NULOS":
        return " ".join(mensaje_isnull_validar_partes(hechos))
    if tipo == "PISTA_SIN_WITH":
        return mensaje_pista_sin_with(hechos)
    if tipo == "DROP_TEMPORAL_INEXISTENTE":
        return mensaje_drop_temporal_inexistente(hechos)
    return mensaje_agrupado(hechos)


CON_CONSULTA_DE_NULOS = {"ISNULL_VALIDAR_NULOS", "ISNULL_EN_CONDICION"}


# «Fin de archivo inesperado»: el código termina con algo sin cerrar (un BEGIN, un paréntesis, un CASE…).
ERROR_FIN_DE_ARCHIVO = 46029
_BLOQUE = re.compile(
    r"(?<![\w@#$])(?:(BEGIN)(?!\s+(?:TRAN|TRANSACTION|DISTRIBUTED|DIALOG|CONVERSATION)\b)|(CASE)|(END))\b",
    re.IGNORECASE,
)


def _sin_cerrar(sql: str) -> List[str]:
    """Lo que quedó abierto al final, del más externo al más interno: ['BEGIN', 'CASE', '(']. Sin comentarios ni
    textos: cada BEGIN (también BEGIN TRY / CATCH) y cada CASE se cierran con su END, en orden."""
    from app.analizadores.analizador_procedimientos_normales import _quitar_comentarios
    limpio = _quitar_comentarios(sql)
    pila: List[str] = []
    for marca in _BLOQUE.finditer(limpio):
        if marca.group(3):
            if pila:
                pila.pop()
        else:
            pila.append("BEGIN" if marca.group(1) else "CASE")
    pila.extend(["("] * max(0, limpio.count("(") - limpio.count(")")))
    return pila


# Qué quedó sin cerrar y cómo se revisa (usuaria, 18 nov.: «cuando es de paréntesis que muestre que es de
# paréntesis y cuando es de END que muestre de END»).
_ABIERTO = {
    "BEGIN": ("un bloque BEGIN", "bloques BEGIN", "cada BEGIN tenga su END"),
    "CASE": ("un CASE", "CASE", "cada CASE tenga su END"),
    "(": ("un paréntesis", "paréntesis", "cada paréntesis de apertura tenga su cierre"),
}


def _mensaje_sin_cerrar(abiertos: List[str], sql: str) -> str:
    tipos = [tipo for tipo in _ABIERTO if tipo in abiertos]
    que = []
    for tipo in tipos:
        uno, varios, _ = _ABIERTO[tipo]
        cantidad = abiertos.count(tipo)
        que.append(uno if cantidad == 1 else f"{cantidad} {varios}")
    revisar = " y que ".join(_ABIERTO[tipo][2] for tipo in tipos)
    return (f"Se identificó que el código termina sin cerrar {' y '.join(que)}. Se recomienda revisar que {revisar}, "
            f"ya que SQL Server no podrá {_que_no_se_podra(sql)}.")


def _que_no_se_podra(sql: str) -> str:
    objeto = re.search(r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?(PROC(?:EDURE)?|FUNCTION|TRIGGER|VIEW)\b", sql,
                       re.IGNORECASE)
    if not objeto:
        return "ejecutar el código"
    tipo = objeto.group(1).upper()
    return {"FUNCTION": "crear la función", "TRIGGER": "crear el trigger", "VIEW": "crear la vista"}.get(
        tipo, "crear el procedimiento")


def ultima_linea(sql: str) -> int:
    """Última línea con contenido: la de «Fin de archivo inesperado» es una que no existe (una más que el código)."""
    lineas = sql.splitlines()
    while lineas and not lineas[-1].strip():
        lineas.pop()
    return max(1, len(lineas))


# --- «Sintaxis incorrecta cerca de 'X'» con el texto de la línea y, en los casos comunes, qué hacer (usuaria, 23 nov.:
# «solo dice un posible pero no dice cuál es el error»). Caso real: «CREATE PROCEDURE CLICKTOPAY.PA_Cliente_Sel_PorId;»
_CERCA_DE = re.compile(r"(?:cerca de|near)\s+'(?P<token>.*)'\s*\.?\s*$", re.IGNORECASE)
_NOMBRE_DEL_OBJETO_AL_FINAL = re.compile(
    r"\b(?:CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?(?P<tipo>PROC(?:EDURE)?|FUNCTION|TRIGGER|VIEW)\s+"
    r"(?:\[[^\]]+\]|[\w$#]+)(?:\s*\.\s*(?:\[[^\]]+\]|[\w$#]+)){0,2}\s*$",
    re.IGNORECASE)
_PARAMETRO_AL_FINAL = re.compile(r"@\w+\s+(?:AS\s+)?[\w.\[\]]+(?:\s*\([^()]*\))?(?:\s*=\s*\S+)?(?:\s+(?:OUT|OUTPUT|READONLY))*\s*$",
                                 re.IGNORECASE)
_OBJETO = {"PROC": "del procedimiento", "PROCEDURE": "del procedimiento", "FUNCTION": "de la función",
           "TRIGGER": "del trigger", "VIEW": "de la vista"}


_INICIO_QUE_HACER = re.compile(r"[».)]\s*\.?\s+(?=(?:Retirarlo|Reemplazarlo por una coma|Agregar la coma|Revisar esa parte)\b)")


def _fragmento(linea: str, columna: int) -> str:
    """El texto de la línea (sin sangría); si es muy largo, el tramo alrededor de la columna del error."""
    sangria = len(linea) - len(linea.lstrip())
    texto, columna = linea.strip(), max(0, columna - 1 - sangria)
    if len(texto) <= 90:
        return texto
    inicio = max(0, columna - 55)
    fin = min(len(texto), columna + 30)
    # Cortar en un espacio, sin partir palabras.
    if inicio and " " in texto[inicio:columna]:
        inicio = texto.index(" ", inicio) + 1
    if fin < len(texto) and " " in texto[columna:fin]:
        fin = texto.rindex(" ", columna, fin)
    return ("…" if inicio else "") + texto[inicio:fin].strip() + ("…" if fin < len(texto) else "")


def _sin_comentario_final(linea: str) -> str:
    return re.sub(r"--.*$", "", linea).rstrip()


def _mensaje_cerca_de(error: Dict, sql: str) -> Optional[str]:
    """Mensaje con el texto de la línea del error; None si el error no dice «cerca de 'X'»."""
    cerca = _CERCA_DE.search(str(error.get("mensaje", "")))
    lineas = sql.splitlines()
    numero = int(error.get("linea") or 0)
    if not cerca or not 1 <= numero <= len(lineas):
        return None
    token, linea, columna = cerca.group("token"), lineas[numero - 1], int(error.get("columna") or 1)
    antes = _sin_comentario_final(linea[:max(0, columna - 1)])
    fragmento = _fragmento(linea, columna)
    no_podra = _que_no_se_podra(sql)
    if token == ";":
        objeto = _NOMBRE_DEL_OBJETO_AL_FINAL.search(antes)
        if objeto:
            de = _OBJETO.get(objeto.group("tipo").upper(), "del objeto")
            return (f"Se identificó que sobra un punto y coma (;) después del nombre {de}: «{fragmento}» (línea "
                    f"{numero}). Retirarlo, ya que separa el nombre de sus parámetros y SQL Server no podrá {no_podra}.")
        if _PARAMETRO_AL_FINAL.search(antes):
            return (f"Se identificó que hay un punto y coma (;) entre los parámetros, donde va una coma: «{fragmento}» (línea "
                    f"{numero}). Reemplazarlo por una coma, ya que SQL Server no podrá {no_podra}.")
    if token.startswith("@") and not antes.strip():
        # El parámetro empieza la línea: ¿la anterior con código es otro parámetro sin la coma final?
        anterior = next(((n, _sin_comentario_final(lineas[n - 1])) for n in range(numero - 1, 0, -1)
                         if _sin_comentario_final(lineas[n - 1]).strip()), None)
        if anterior and _PARAMETRO_AL_FINAL.search(anterior[1]) and not anterior[1].rstrip().endswith(","):
            return (f"Se identificó que falta una coma entre los parámetros: «{anterior[1].strip()}» (línea "
                    f"{anterior[0]}) no termina en coma antes de «{fragmento}». Agregar la coma al final de la línea "
                    f"{anterior[0]}, ya que SQL Server no podrá {no_podra}.")
    return (f"Se identificó un error de sintaxis cerca de «{token}»: «{fragmento}» (línea {numero}). Revisar esa parte "
            f"o la línea anterior (comas, paréntesis, comillas, BEGIN/END), ya que SQL Server no podrá {no_podra} con "
            f"este error.")


def mensaje_error_sintaxis(error: Dict, sql: str = "") -> str:
    # Falta el END de un BEGIN o de un CASE, o el cierre de un paréntesis (texto de la usuaria, 18 nov.). Si no se
    # encuentra qué quedó abierto, sigue el mensaje general.
    abiertos = _sin_cerrar(sql) if error.get("numero") == ERROR_FIN_DE_ARCHIVO and sql else []
    if abiertos:
        return _mensaje_sin_cerrar(abiertos, sql)
    especifico = _mensaje_cerca_de(error, sql) if sql else None
    if especifico:
        return especifico
    if error.get("numero") == ERROR_FIN_DE_ARCHIVO and sql:
        error = {**error, "linea": ultima_linea(sql), "columna": 1}
    mensaje = str(error.get("mensaje", "")).strip()
    if mensaje and not mensaje.endswith("."):
        mensaje += "."
    return (
        f"Se identificó un error de sintaxis en la columna {error.get('columna')}: "
        f"{mensaje} Corregir la estructura en la línea indicada o justo antes (comas, paréntesis, comillas, BEGIN/END), "
        f"ya que SQL Server no podrá crear ni ejecutar el código con este error."
    )


def _hallazgo(linea, regla: str, mensaje: str, severidad: Severidad = Severidad.CRITICO) -> Hallazgo:
    return Hallazgo(linea=int(linea or 1), origen=OrigenAnalisis.REGLAS_ESTATICAS, severidad=severidad,
                    regla=regla, mensaje=mensaje)


def _con_comentario_sin_apertura(errores: List[Hallazgo], sql: str) -> List[Hallazgo]:
    """Falta el /* de un comentario (usuaria, 23 nov.): los errores de sintaxis hasta el */ huérfano son consecuencia
    de eso, así que se cambian por una sola observación que dice qué pasó. Los errores de después se conservan."""
    if not errores:
        return errores
    tramo = encabezado_sin_abrir(sql)
    if tramo is None:
        return errores
    inicio, fin = tramo
    linea_cierre = linea_de(sql, fin - 2)
    antes = [h for h in errores if h.linea <= linea_cierre]
    if not antes:
        return errores
    hallazgo = _hallazgo(linea_de(sql, inicio), "ERROR_SINTAXIS",
                         mensaje_comentario_sin_apertura(sql, inicio, fin, _que_no_se_podra(sql)))
    hallazgo.lineas = lineas_del_encabezado(sql, inicio, fin)
    return [hallazgo] + [h for h in errores if h.linea > linea_cierre]


# «CREATE SCHEMA X» dentro de BEGIN TRY / BEGIN TRANSACTION (usuaria, 8 dic., PRB05 102PSN2026_SCHEMA.sql): SQL
# Server exige que sea la única instrucción de su lote (comprobado en SQLEXPRESS: error 156 «cerca de SCHEMA»).
# No es grave (no crea nada a medias): una sola observación media con la recomendación de separarlo con GO, en lugar
# de los errores de sintaxis de esa línea.
REGLA_CREATE_SCHEMA = "CREATE_SCHEMA_EN_BLOQUE"
_CREATE_SCHEMA = re.compile(r"\bCREATE\s+SCHEMA\s+(\[?[A-Za-z_][\w]*\]?)", re.IGNORECASE)
_SEPARADOR_GO = re.compile(r"^[ \t]*GO[ \t]*(?:--[^\n]*)?$", re.IGNORECASE | re.MULTILINE)


def _sin_comentarios(sql: str) -> str:
    """El texto con los comentarios cambiados por espacios (mismas posiciones y líneas)."""
    def blanco(match):
        return re.sub(r"[^\n]", " ", match.group(0))
    return re.sub(r"/\*.*?\*/|--[^\n]*", blanco, sql, flags=re.DOTALL)


def _con_create_schema_en_bloque(errores: List[Hallazgo], sql: str) -> List[Hallazgo]:
    if not errores:
        return errores
    limpio = _sin_comentarios(sql)
    cortes = [0] + [m.end() for m in _SEPARADOR_GO.finditer(limpio)]
    resultado = list(errores)
    for match in _CREATE_SCHEMA.finditer(limpio):
        inicio_lote = max(c for c in cortes if c <= match.start())
        if not limpio[inicio_lote:match.start()].strip():
            continue  # está solo al inicio de su lote: correcto
        linea = linea_de(sql, match.start())
        if not any(h.regla == "ERROR_SINTAXIS" and h.linea == linea for h in resultado):
            continue
        esquema = match.group(1).strip("[]")
        hallazgo = _hallazgo(linea, REGLA_CREATE_SCHEMA,
                             f"Se identificó la creación del esquema {esquema} dentro de un bloque con otras "
                             f"instrucciones (BEGIN TRY / BEGIN TRANSACTION). Se recomienda ejecutar CREATE SCHEMA "
                             f"por separado y finalizarlo con GO, ya que SQL Server exige que sea la única "
                             f"instrucción de su bloque.", Severidad.MEDIO)
        resultado = [h for h in resultado if not (h.regla == "ERROR_SINTAXIS" and h.linea == linea)] + [hallazgo]
    return sorted(resultado, key=lambda h: h.linea)


def validar_estructura(sql: str) -> Optional[List[Hallazgo]]:
    """
    Validación SQL Server: errores de sintaxis y, si no hay, lo que revisa el árbol de ScriptDom (lo que hace
    fallar el script, errores silenciosos, rendimiento, seguridad y mantenibilidad). Varios casos del mismo
    tipo van en una sola observación. None si ScriptDom no está disponible.
    """
    lectura = LECTOR_SCRIPTDOM.leer(sql)
    if lectura is None:
        return None
    hallazgos = [
        _hallazgo(ultima_linea(sql) if error.get("numero") == ERROR_FIN_DE_ARCHIVO else error.get("linea"),
                  "ERROR_SINTAXIS", mensaje_error_sintaxis(error, sql))
        for error in lectura["errores"]
    ]
    hallazgos = _con_comentario_sin_apertura(hallazgos, sql)
    hallazgos = _con_create_schema_en_bloque(hallazgos, sql)
    for hallazgo in hallazgos:
        # El texto de la línea citada puede traer puntos: se indica dónde empieza el «Qué hacer» (23 nov.).
        que_hacer = _INICIO_QUE_HACER.search(hallazgo.mensaje)
        if que_hacer:
            hallazgo.inicio_que_hacer = que_hacer.end()
    por_tipo: Dict[str, List[Dict]] = {}
    for hecho in lectura["hechos"]:
        # CONVERT(VARCHAR, x, formato): solo los formatos de fecha que nunca pasan de 30 caracteres van aparte (bajo);
        # con cualquier otro el texto se puede cortar y sigue siendo «VARCHAR sin tamaño» (alto).
        if hecho.get("tipo") == "VARCHAR_SIN_TAMANO_FECHA" and not es_formato_de_fecha_corto(hecho.get("estilo")):
            hecho["tipo"] = "VARCHAR_SIN_TAMANO"
        if hecho.get("tipo") in MENSAJES:
            por_tipo.setdefault(hecho["tipo"], []).append(hecho)
    for tipo, hechos in por_tipo.items():
        mensaje = mensaje_del_tipo(tipo, hechos)
        grupos = (grupos_isnull_validar(hechos) if tipo == "ISNULL_VALIDAR_NULOS"
                  else grupos_dato_cortado(hechos) if tipo == "DATO_CORTADO_EN_VARIABLE" else None)
        if not mensaje:
            continue
        # La línea del hallazgo es la suya; arriba de la tarjeta van también las que el texto ya no dice.
        propias = sorted({int(h["linea"]) for h in hechos if mensaje_hecho(h)})
        lineas = sorted({int(n) for h in hechos if mensaje_hecho(h) for n in lineas_del_hecho(h)})
        hallazgo = _hallazgo(propias[0], tipo, mensaje, severidad(tipo))
        if len(lineas) > 1:
            hallazgo.lineas = lineas  # para recorrerlas con la barra «1 de N»
        if tipo in CON_CONSULTA_DE_NULOS:
            hallazgo.consulta = consulta_de_nulos(hechos)  # botón «Copiar consulta de validación»
        elif tipo == "CONVERSION_PREVISIBLE_VALIDAR":
            hallazgo.consulta = consulta_de_tipos(hechos)  # el tipo real de cada columna comparada (22 nov.)
        if grupos:
            hallazgo.grupos = grupos  # la pantalla lo muestra como tabla (ISNULL: Tabla | Columnas; dato cortado)
            # Una parada por cada ISNULL, tabla por tabla (como «COLLATE no especificado»): «6 casos».
            hallazgo.lineas = [linea for grupo in grupos for linea in grupo["lineas"]]
        hallazgos.append(hallazgo)
    return hallazgos
