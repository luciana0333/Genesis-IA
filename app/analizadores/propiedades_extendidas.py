# -*- coding: utf-8 -*-
"""
propiedades_extendidas.py
-------------------------
Lector de scripts de diccionario (sys.sp_addextendedproperty /
sys.sp_updateextendedproperty) compartido por los analizadores de
diccionario de tablas y de procedimientos.

No depende de que las sentencias se separen con GO: recorre el script como
lo haría SQL Server, así que reconoce cada llamada se termine con GO, con
";", con ambos o sin nada. Además:

- respeta las cadenas: un ";" o un "EXEC" dentro de una descripción no
  corta la sentencia, y entiende las comillas escapadas ('');
- ignora los comentarios -- y /* */ (un EXEC comentado no cuenta);
- acepta "sys." opcional, EXEC o EXECUTE, parámetros con nombre o
  posicionales y valores con o sin comillas;
- registra errores de sintaxis (coma sobrante, falta de "=", cadena sin
  cerrar, parámetro desconocido...) con la línea donde ocurren.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# Orden oficial de los parámetros, usado para las llamadas posicionales.
PARAMETROS = (
    "name", "value",
    "level0type", "level0name",
    "level1type", "level1name",
    "level2type", "level2name",
)

# EXEC sp_addextendedproperty, sys.sp_…, y también con la base delante: DBAGENDACOMERCIAL.sys.sp_… o Base..sp_…
# (caso real, 20 nov.: con la base delante no se leía el diccionario y decía que las columnas no estaban documentadas).
_INICIO_LLAMADA = re.compile(
    r"\bEXEC(?:UTE)?\s+(?:\[?[A-Za-z_][\w$#]*\]?\s*\.\s*(?:\.\s*)?){0,2}\[?sp_(add|update)extendedproperty\]?(?![\w$#@])",
    re.IGNORECASE,
)
_PALABRA = re.compile(r"[A-Za-z_#][\w$#]*")
_NUMERO = re.compile(r"[+-]?\d+(?:\.\d+)?")


@dataclass
class ValorArgumento:
    """Valor de un parámetro tal como aparece en el script."""
    crudo: str            # texto original: N'Cliente', dbo, [dbo], NULL
    texto: str            # valor efectivo: Cliente, dbo
    entre_comillas: bool  # True si es una cadena '...' o N'...'


@dataclass
class LlamadaPropiedad:
    """Una llamada a sp_addextendedproperty / sp_updateextendedproperty."""
    posicion: int
    linea: int
    operacion: str  # "add" | "update"
    argumentos: Dict[str, ValorArgumento] = field(default_factory=dict)
    errores: List[Tuple[int, str]] = field(default_factory=list)  # (línea, mensaje)
    repetidos: List[str] = field(default_factory=list)

    def texto(self, parametro: str) -> str:
        valor = self.argumentos.get(parametro)
        return valor.texto.strip() if valor else ""

    def tiene(self, parametro: str) -> bool:
        return parametro in self.argumentos


# ---------------------------------------------------------------------------
# PREPROCESO: comentarios y cadenas
# ---------------------------------------------------------------------------

def _neutralizar_comentarios(texto: str) -> Tuple[str, List[Tuple[int, int]]]:
    """
    Reemplaza los comentarios por espacios (conservando saltos de línea y
    posiciones) y devuelve también los rangos [inicio, fin) de las cadenas.
    """
    salida = list(texto)
    cadenas: List[Tuple[int, int]] = []
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if c == "'":
            inicio = i
            i += 1
            while i < n:
                if texto[i] == "'":
                    if i + 1 < n and texto[i + 1] == "'":
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            cadenas.append((inicio, i))
            continue
        if texto.startswith("--", i):
            fin = texto.find("\n", i)
            fin = n if fin == -1 else fin
            for j in range(i, fin):
                salida[j] = " "
            i = fin
            continue
        if texto.startswith("/*", i):
            fin = texto.find("*/", i + 2)
            fin = n if fin == -1 else fin + 2
            for j in range(i, fin):
                if salida[j] not in "\r\n":
                    salida[j] = " "
            i = fin
            continue
        i += 1
    return "".join(salida), cadenas


def _dentro_de_cadena(posicion: int, cadenas: List[Tuple[int, int]]) -> bool:
    return any(inicio <= posicion < fin for inicio, fin in cadenas)


def _linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


# ---------------------------------------------------------------------------
# ANÁLISIS LÉXICO DE LOS ARGUMENTOS
# ---------------------------------------------------------------------------

@dataclass
class _Token:
    tipo: str   # parametro | igual | coma | puntoycoma | cadena | valor | fin | otro
    crudo: str
    inicio: int
    fin: int
    cadena_cerrada: bool = True


def _siguiente_token(texto: str, i: int) -> _Token:
    n = len(texto)
    while i < n and texto[i].isspace():
        i += 1
    if i >= n:
        return _Token("fin", "", n, n)
    c = texto[i]
    if c == "@":
        m = _PALABRA.match(texto, i + 1)
        fin = m.end() if m else i + 1
        return _Token("parametro", texto[i:fin], i, fin)
    if c == "=":
        return _Token("igual", c, i, i + 1)
    if c == ",":
        return _Token("coma", c, i, i + 1)
    if c == ";":
        return _Token("puntoycoma", c, i, i + 1)
    if c == "'" or (c in "Nn" and i + 1 < n and texto[i + 1] == "'"):
        j = i + (2 if c != "'" else 1)
        cerrada = False
        while j < n:
            if texto[j] == "'":
                if j + 1 < n and texto[j + 1] == "'":
                    j += 2
                    continue
                j += 1
                cerrada = True
                break
            j += 1
        return _Token("cadena", texto[i:j], i, j, cerrada)
    if c == "[":
        fin = texto.find("]", i)
        fin = n if fin == -1 else fin + 1
        return _Token("valor", texto[i:fin], i, fin)
    m = _NUMERO.match(texto, i) or _PALABRA.match(texto, i)
    if m:
        return _Token("valor", m.group(0), i, m.end())
    return _Token("otro", c, i, i + 1)


def _valor_desde_token(token: _Token) -> ValorArgumento:
    crudo = token.crudo
    if token.tipo == "cadena":
        contenido = crudo[2:] if crudo[:1] in "Nn" else crudo[1:]
        if token.cadena_cerrada:
            contenido = contenido[:-1]
        return ValorArgumento(crudo, contenido.replace("''", "'"), True)
    if crudo.startswith("[") and crudo.endswith("]"):
        return ValorArgumento(crudo, crudo[1:-1], False)
    if crudo.upper() == "NULL":
        return ValorArgumento(crudo, "", False)
    return ValorArgumento(crudo, crudo, False)


# Palabras con las que empieza otra sentencia de T-SQL: cierran la anterior aunque falte el ';'
# (ej.: el COMMIT TRANSACTION o el END TRY que siguen al último sp_addextendedproperty del script).
_INICIO_DE_SENTENCIA = {
    "GO", "EXEC", "EXECUTE", "COMMIT", "ROLLBACK", "BEGIN", "END", "SET", "PRINT", "IF", "ELSE", "DECLARE",
    "SELECT", "INSERT", "UPDATE", "DELETE", "MERGE", "RETURN", "WHILE", "RAISERROR", "THROW", "SAVE", "USE",
    "CREATE", "ALTER", "DROP", "TRUNCATE", "WAITFOR",
}


def _es_fin_de_sentencia(token: _Token) -> bool:
    """El fin del texto o el inicio de otra sentencia (GO, EXEC, COMMIT, END...) cierran la sentencia."""
    return token.tipo == "fin" or (token.tipo == "valor" and token.crudo.upper() in _INICIO_DE_SENTENCIA)


def _leer_argumentos(texto: str, i: int, llamada: LlamadaPropiedad, original: str) -> None:
    posicional = 0
    esperando_argumento = True
    ultimo: Optional[str] = None
    ultima_coma = i

    def error(posicion: int, mensaje: str) -> None:
        llamada.errores.append((_linea(original, posicion), mensaje))

    def guardar(nombre: str, valor: ValorArgumento, posicion: int) -> None:
        if nombre in llamada.argumentos:
            llamada.repetidos.append(nombre)
            error(posicion, f"El dato @{nombre} aparece dos veces en la misma sentencia. Retirar uno de ellos, ya que SQL Server no acepta datos repetidos.")
        llamada.argumentos[nombre] = valor

    while True:
        token = _siguiente_token(texto, i)

        if esperando_argumento:
            if token.tipo == "parametro":
                nombre = token.crudo[1:].lower()
                if nombre not in PARAMETROS:
                    error(token.inicio, f"Se verificó que {token.crudo} no es un dato válido de la sentencia. Revisar si está mal escrito, ya que los datos válidos son @name, @value, @level0type, @level0name, @level1type, @level1name, @level2type y @level2name.")
                igual = _siguiente_token(texto, token.fin)
                if igual.tipo == "igual":
                    valor = _siguiente_token(texto, igual.fin)
                else:
                    # Se recupera tomando el siguiente valor como si tuviera '='.
                    error(token.inicio, f"Falta el signo '=' después de {token.crudo}. Colocarlo (ej.: «{token.crudo} = N'texto'»), ya que sin él la sentencia no se ejecuta.")
                    valor = igual
                if valor.tipo not in ("cadena", "valor") or _es_fin_de_sentencia(valor):
                    error(token.inicio, f"{token.crudo} no tiene valor. Completar su valor (ej.: «{token.crudo} = N'texto'»), ya que sin él la sentencia no se ejecuta.")
                    i = igual.fin if igual.tipo == "igual" else token.fin
                    esperando_argumento = False
                    ultimo = nombre
                    continue
                if valor.tipo == "cadena" and not valor.cadena_cerrada:
                    error(valor.inicio, f"Al texto de {token.crudo} le falta la comilla de cierre ('). Agregarla al final del valor, ya que sin ella la sentencia no se ejecuta.")
                guardar(nombre, _valor_desde_token(valor), token.inicio)
                i = valor.fin
                esperando_argumento = False
                ultimo = nombre
                continue

            if token.tipo in ("cadena", "valor") and not _es_fin_de_sentencia(token):
                if posicional >= len(PARAMETROS):
                    error(token.inicio, "La sentencia tiene más valores de los que acepta (máximo 8). Revisar si sobra alguno, ya que SQL Server no la ejecutará.")
                else:
                    guardar(PARAMETROS[posicional], _valor_desde_token(token), token.inicio)
                    ultimo = PARAMETROS[posicional]
                posicional += 1
                i = token.fin
                esperando_argumento = False
                continue

            # Se esperaba un argumento y no llegó: coma sobrante o sentencia vacía.
            if ultimo is not None:
                error(ultima_coma, f"Se detectó una coma de más al final de la sentencia, después de @{ultimo}. Retirar la coma, ya que impide ejecutar el script.")
            elif not llamada.argumentos:
                error(token.inicio, "La sentencia sp_addextendedproperty está vacía. Completar el nombre de la propiedad, la descripción y los datos del objeto, ya que sin ellos no se puede ejecutar.")
            return

        # Después de un valor solo puede venir ",", ";" o el fin de la sentencia.
        if token.tipo == "coma":
            ultima_coma = token.inicio
            i = token.fin
            esperando_argumento = True
            continue
        if token.tipo == "puntoycoma" or _es_fin_de_sentencia(token):
            return
        if token.tipo == "parametro":
            error(token.inicio, f"Falta una coma entre @{ultimo} y {token.crudo}. Colocar la coma para separar los datos, ya que sin ella la sentencia no se ejecuta.")
            esperando_argumento = True
            continue
        error(token.inicio, f"Se detectó texto que sobra después de @{ultimo}: '{token.crudo}'. Retirar ese texto, ya que impide ejecutar la sentencia.")
        return


# ---------------------------------------------------------------------------
# API PÚBLICA
# ---------------------------------------------------------------------------

_NIVELES = ("name", "level0type", "level0name", "level1type", "level1name", "level2type", "level2name")


def clave_completa(llamada: "LlamadaPropiedad") -> Tuple[str, ...]:
    """Todo lo que identifica la propiedad: nombre, esquema, tipo, objeto y parámetro o columna.

    Dos sentencias son la misma propiedad (y la segunda falla en SQL Server) solo si todo es igual (usuaria, 21 nov.).
    """
    return tuple(llamada.texto(nivel).strip("[]").upper() for nivel in _NIVELES)


def leer_propiedades_extendidas(texto: str) -> List[LlamadaPropiedad]:
    """Devuelve cada llamada a sp_add/updateextendedproperty del script."""
    if not texto:
        return []
    limpio, cadenas = _neutralizar_comentarios(texto)
    llamadas: List[LlamadaPropiedad] = []
    for coincidencia in _INICIO_LLAMADA.finditer(limpio):
        if _dentro_de_cadena(coincidencia.start(), cadenas):
            continue
        llamada = LlamadaPropiedad(
            posicion=coincidencia.start(),
            linea=_linea(texto, coincidencia.start()),
            operacion=coincidencia.group(1).lower(),
        )
        _leer_argumentos(limpio, coincidencia.end(), llamada, texto)
        # Un nivel en NULL (sin comillas) es como no indicarlo: así lo entiende SQL Server y así lo escribe SSMS
        # («Script as»: @level2type=NULL, @level2name=NULL en la descripción de la tabla o del procedimiento).
        # Antes se leía como un tipo de nivel y la descripción no se reconocía (9 dic., pruebas de calidad).
        for nivel in [n for n, v in llamada.argumentos.items()
                      if n.startswith("level") and not v.entre_comillas and v.crudo.upper() == "NULL"]:
            del llamada.argumentos[nivel]
        llamadas.append(llamada)
    return llamadas


def como_llamadas_crudas(llamadas: List[LlamadaPropiedad]) -> List[Tuple[int, Dict[str, str]]]:
    """
    Adaptador al formato histórico [(posición, {parámetro: valor_crudo})]
    que usan los validadores del diccionario de procedimientos.
    """
    return [
        (llamada.posicion, {nombre: valor.crudo for nombre, valor in llamada.argumentos.items()})
        for llamada in llamadas
    ]


def descripcion_mal_escrita(nombre: str) -> bool:
    """
    El nombre de la propiedad parece MS_Description pero está mal escrito
    (MS_Descripcion, Descripcion, MSDescription, MS_Desc...). Así la
    descripción se guarda, pero no se reconoce como la del diccionario.
    """
    if (nombre or "").strip().upper() == "MS_DESCRIPTION":
        return False
    clave = re.sub(r"[^A-Z]", "", (nombre or "").upper())
    if not clave:
        return False
    return "DESCRIP" in clave or clave.startswith("MSDESC")
