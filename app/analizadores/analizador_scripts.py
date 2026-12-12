# -*- coding: utf-8 -*-
"""
Revisión de scripts de datos (INSERT, UPDATE, DELETE que se ejecutan una vez) en el módulo Procedimientos, pestaña
«Script de datos». Lo que pidió la usuaria (29 nov. 2026):

- Las mismas buenas prácticas de los procedimientos (LTRIM/RTRIM → TRIM, NOLOCK en la tabla que se actualiza, SELECT *,
  sin WHERE, etc.). La cantidad de datos (inserciones masivas) no se observa.
- Nada del nombre ni del encabezado: son propios del script.
- Si abre una transacción: COMMIT (regla de siempre) y ROLLBACK (nueva). Si modifica datos sin transacción, se recomienda
  ponerla, para tener control si algo falla. Validar la transacción abierta
  (@@TRANCOUNT) y las columnas del INSERT contra sus valores ya los marca el Validador SQL Server.
- Tabla sin esquema (media): SQL Server la busca primero en el esquema del usuario.
- INSERT a una tabla física sin lista de columnas (baja desde el 1 dic.: el INSERT funciona hoy; solo falla si la tabla
  cambia, y en scripts no somos tan exigentes). No a tablas temporales ni a variables de tabla («que no sea muy al
  extremo»).
"""

import re
from typing import Dict, List, Set, Tuple

from app.analizadores.analizador_procedimientos_normales import verificar_procedimiento_normal
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.reglas.reglas_procedimientos_normales import REGLAS_PROCEDIMIENTOS_NORMALES

_COMENTARIOS = re.compile(r"/\*[\s\S]*?(?:\*/|$)|--[^\n]*")
_TEXTOS = re.compile(r"N?'(?:[^']|'')*'?")
_PARTE = r'(?:\[[^\]]+\]|"[^"]+"|[A-Za-z_#@][\w$#@]*)'
_NOMBRE = rf"(?P<nombre>{_PARTE}(?:\s*\.(?:\s*\.)?\s*{_PARTE}){{0,3}})"

# Lo propio de los procedimientos que en un script no se observa (nombre, encabezado, parámetros, CREATE OR ALTER).
_NO_APLICA = {
    "ENCABEZADO_PROCEDIMIENTO", "NOMBRE_ENCABEZADO_DISTINTO", "CREATE_OR_ALTER", "VARIABLE_SIN_PREFIJO_TIPO",
    "PARAMETRO_SIN_PREFIJO_TIPO", "TEMPORAL_EXTERNA",
    # En un script de datos el WHILE se deja pasar (usuaria, 30 nov., 215PSN2026_INSERT_HIST: recorre los meses y
    # ejecuta un procedimiento por mes). En scripts se revisa que estén completos y bien hechos, sin tanta exigencia.
    "WHILE_PROHIBIDO",
}
_NO_APLICA_PREFIJOS = ("PROCEDIMIENTO_", "FUNCION_", "ENCABEZADO_FUNCION")

# Lo único que se revisa en un script de datos (usuaria, 8 dic., PRB05: «el script no es tan crítico, solo cosas
# puntuales»). Lista cerrada: una regla nueva de Procedimientos no entra a los scripts sin que ella lo decida.
# Ya no se observan (antes sí): tabla sin esquema, modifica datos sin transacción, CAST en
# JOIN, VARCHAR(MAX), NOLOCK, temporales sin uso o con tipos distintos, etc. Las columnas del INSERT contra sus valores
# las sigue marcando el Validador SQL Server.
SE_REVISA_EN_SCRIPTS = {
    "SELECT_ESTRELLA_PROHIBIDO",
    "SELECT_INTO_PROHIBIDO",
    "VARIABLE_DECLARADA_SIN_USO",
    "CODIGO_SQL_COMENTADO",
    "TRANSACCION_SIN_COMMIT",
    "SCRIPT_TRANSACCION_SIN_ROLLBACK",
    "RAISERROR_USAR_THROW",
    "LTRIM_RTRIM_PROHIBIDO",
    "IN_CON_UN_SOLO_VALOR",
    # Sin lista de columnas no se puede comprobar que los valores calcen con la tabla (usuaria, 8 dic.: «antes sí lo
    # marcaba; muévelo a la lista nueva»).
    "SCRIPT_INSERT_SIN_COLUMNAS",
}

_INICIO_TRANSACCION = re.compile(r"\bBEGIN\s+(?:DISTRIBUTED\s+)?TRAN(?:SACTION)?\b", re.IGNORECASE)
_ROLLBACK = re.compile(r"\bROLLBACK\b", re.IGNORECASE)

# Dónde aparece una tabla. El nombre que sigue puede ser un alias (UPDATE E SET … FROM BI_CARTERA E): se descarta.
_REFERENCIAS = re.compile(
    rf"\b(?:FROM|JOIN|INTO|UPDATE|MERGE(?:\s+INTO)?|TRUNCATE\s+TABLE|DELETE(?:\s+FROM)?)\s+{_NOMBRE}",
    re.IGNORECASE)
_ALIAS = re.compile(rf"\b(?:FROM|JOIN)\s+{_PARTE}(?:\s*\.(?:\s*\.)?\s*{_PARTE}){{0,3}}\s+(?:AS\s+)?(?P<alias>[A-Za-z_]\w*)",
                    re.IGNORECASE)
_CTE = re.compile(r"(?:\bWITH|,)\s*(?P<nombre>[A-Za-z_]\w*)\s*(?:\([^()]*\))?\s*AS\s*\(", re.IGNORECASE)
_PALABRAS = {
    "SELECT", "SET", "WHERE", "VALUES", "OUTPUT", "WITH", "ON", "AS", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "OUTER",
    "JOIN", "GROUP", "ORDER", "HAVING", "UNION", "EXCEPT", "INTERSECT", "WHEN", "THEN", "USING", "TOP", "INSERTED",
    "DELETED", "TABLE", "OPTION", "BEGIN", "END", "EXEC", "EXECUTE", "DEFAULT", "IF", "ELSE", "GO", "APPLY",
}
_INSERT_SIN_COLUMNAS = re.compile(
    rf"\bINSERT\s+(?:INTO\s+)?{_NOMBRE}\s*(?:WITH\s*\([^()]*\)\s*)?(?P<siguiente>VALUES|SELECT|EXEC(?:UTE)?\b|WITH\b|\()",
    re.IGNORECASE)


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


def _limpio(nombre: str) -> str:
    return re.sub(r"\s+", "", nombre)


def _y(cosas: List[str]) -> str:
    return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]


def _no_es_tabla_fisica(nombre: str, despues: str, aliases: Set[str], ctes: Set[str]) -> bool:
    partes = re.split(r"\s*\.\s*", nombre)
    simple = partes[-1].strip('[]"')
    return (nombre.startswith(("#", "@")) or simple.upper() in _PALABRAS or despues.lstrip().startswith("(")
            or simple.lower() in aliases or simple.lower() in ctes)


def _validar_tablas_sin_esquema(texto: str, limpio: str) -> List[Hallazgo]:
    aliases = {m.group("alias").lower() for m in _ALIAS.finditer(limpio)
               if m.group("alias").upper() not in _PALABRAS}
    ctes = {m.group("nombre").lower() for m in _CTE.finditer(limpio)}
    sin_esquema: Dict[str, List[int]] = {}
    for referencia in _REFERENCIAS.finditer(limpio):
        nombre = _limpio(referencia.group("nombre"))
        despues = limpio[referencia.end():]
        # Base..Tabla ya la observa «Esquema omitido entre bases»: no se repite aquí.
        if "." in nombre or despues.lstrip().startswith(".") or _no_es_tabla_fisica(nombre, despues, aliases, ctes):
            continue
        sin_esquema.setdefault(nombre.strip('[]"'), []).append(referencia.start("nombre"))
    if not sin_esquema:
        return []
    tablas = list(sin_esquema)
    posiciones = sorted(p for lista in sin_esquema.values() for p in lista)
    hallazgo = _hallazgo(
        texto, posiciones[0], "SCRIPT_TABLA_SIN_ESQUEMA",
        f"Se identificó que {'la tabla' if len(tablas) == 1 else 'las tablas'} {_y(tablas)} no "
        f"{'indica' if len(tablas) == 1 else 'indican'} su esquema. Se recomienda indicar el esquema "
        f"(ej.: dbo.{tablas[0]}), ya que sin él SQL Server busca la tabla primero en el esquema del usuario y puede "
        f"tomar otra con el mismo nombre.",
    )
    lineas = sorted({_linea(texto, p) for p in posiciones})
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return [hallazgo]


def _validar_insert_sin_columnas(texto: str, limpio: str) -> List[Hallazgo]:
    """
    Todos los INSERT sin columnas en UNA observación (usuaria, 7 dic.: «no debe haber observaciones duplicadas»,
    62PSO2026_Constante salía en dos tarjetas). Con uno, el texto de siempre; con varios, una fila por tabla en la
    pantalla (Tabla | Envía) y «Ver en el código» pasa por cada INSERT.
    """
    casos = []  # (posición, tabla, qué envía, origen)
    for insert in _INSERT_SIN_COLUMNAS.finditer(limpio):
        nombre = _limpio(insert.group("nombre"))
        if nombre.startswith(("#", "@")) or insert.group("siguiente") == "(":
            continue  # temporal, variable de tabla o ya trae la lista de columnas
        siguiente = insert.group("siguiente").upper()
        valores = _cantidad_de_valores(limpio, insert) if siguiente == "VALUES" else 0
        origen = "VALUES" if siguiente == "VALUES" else "EXEC" if siguiente.startswith("EXEC") else "SELECT"
        envia = f"{valores} {'valor' if valores == 1 else 'valores'}" if valores else origen
        casos.append((insert.start(), nombre, envia, origen))
    if not casos:
        return []
    if len(casos) == 1:
        posicion, nombre, envia, origen = casos[0]
        envia = f" que envía {envia}" if origen == "VALUES" and envia != origen else ""
        # «Se identificó …» (lo encontrado) y «Se recomienda …» (el qué hacer), como el resto de mensajes (usuaria, 1 dic.).
        return [_hallazgo(
            texto, posicion, "SCRIPT_INSERT_SIN_COLUMNAS",
            f"Se identificó un INSERT a {nombre}{envia} sin indicar sus columnas. Se recomienda indicarlas "
            f"(ej.: INSERT INTO {nombre} (columna1, columna2, …) {origen} …), ya que así cada valor va a su columna "
            f"aunque la tabla cambie.",
        )]
    por_tabla: Dict[str, Dict] = {}
    for posicion, nombre, envia, _ in casos:
        fila = por_tabla.setdefault(nombre.lower(), {"nombre": nombre, "tipo": "Tabla", "lineas": [], "etiquetas": [],
                                                     "envia": []})
        fila["lineas"].append(_linea(texto, posicion))
        fila["etiquetas"].append(envia)
        if envia not in fila["envia"]:
            fila["envia"].append(envia)
    filas = list(por_tabla.values())
    detalle = "; ".join(f"{fila['nombre']} ({', '.join(fila['envia'])})" for fila in filas)
    hallazgo = _hallazgo(
        texto, casos[0][0], "SCRIPT_INSERT_SIN_COLUMNAS",
        f"Se identificaron {len(casos)} INSERT sin indicar sus columnas: {detalle}. Se recomienda indicarlas en cada "
        f"INSERT (ej.: INSERT INTO {filas[0]['nombre']} (columna1, columna2, …) VALUES …), ya que así cada valor va a "
        f"su columna aunque la tabla cambie.",
    )
    hallazgo.grupos = filas
    hallazgo.lineas = [n for fila in filas for n in fila["lineas"]]
    return [hallazgo]


def _cantidad_de_valores(limpio: str, insert: re.Match) -> int:
    """«VALUES ('2100021', 'VERSION…', 1, FN(…))» → 4: cuenta por comas fuera de paréntesis (los textos ya vienen tapados)."""
    apertura = re.match(r"\s*\(", limpio[insert.end():])
    if not apertura:
        return 0
    profundidad, cantidad = 0, 1
    for caracter in limpio[insert.end() + apertura.end():]:
        if caracter == "(":
            profundidad += 1
        elif caracter == ")":
            if profundidad == 0:
                return cantidad
            profundidad -= 1
        elif caracter == "," and profundidad == 0:
            cantidad += 1
    return 0


_MODIFICA = re.compile(
    rf"\b(?:INSERT(?:\s+INTO)?|UPDATE|DELETE(?:\s+FROM)?|MERGE(?:\s+INTO)?|TRUNCATE\s+TABLE)\s+{_NOMBRE}", re.IGNORECASE)


def _validar_sin_transaccion(texto: str, limpio: str) -> List[Hallazgo]:
    """Modifica tablas físicas sin BEGIN TRANSACTION: se recomienda ponerla, para controlar si algo falla (usuaria)."""
    if _INICIO_TRANSACCION.search(limpio):
        return []
    aliases = {m.group("alias").lower() for m in _ALIAS.finditer(limpio) if m.group("alias").upper() not in _PALABRAS}
    for modifica in _MODIFICA.finditer(limpio):
        nombre = _limpio(modifica.group("nombre"))
        simple = re.split(r"\.", nombre)[-1].strip('[]"').lower()
        if nombre.startswith(("#", "@")) or (simple in aliases and "." not in nombre):
            # temporal, variable de tabla o alias de una tabla (UPDATE E … FROM dbo.Tabla E): se mira la tabla real
            if not (simple in aliases and _tabla_del_alias_es_fisica(limpio, simple)):
                continue
        return [_hallazgo(
            texto, modifica.start(), "SCRIPT_SIN_TRANSACCION",
            "Se identificó que el script modifica datos sin una transacción. Se recomienda ubicarlo dentro de "
            "BEGIN TRY … BEGIN TRANSACTION … COMMIT, con su ROLLBACK en el CATCH, ya que si algo falla a mitad del "
            "script se pueden deshacer los cambios y tener control sobre los errores.",
        )]
    return []


def _tabla_del_alias_es_fisica(limpio: str, alias: str) -> bool:
    for m in _ALIAS.finditer(limpio):
        if m.group("alias").lower() == alias:
            tabla = re.match(rf"\b(?:FROM|JOIN)\s+{_NOMBRE}", m.group(0), re.IGNORECASE)
            return bool(tabla) and not _limpio(tabla.group("nombre")).startswith(("#", "@"))
    return False


def _validar_rollback(texto: str, limpio: str) -> List[Hallazgo]:
    inicio = _INICIO_TRANSACCION.search(limpio)
    if not inicio or _ROLLBACK.search(limpio):
        return []
    return [_hallazgo(
        texto, inicio.start(), "SCRIPT_TRANSACCION_SIN_ROLLBACK",
        "Se detectó una transacción abierta con BEGIN TRANSACTION sin ROLLBACK. Añadir el ROLLBACK en el CATCH "
        "(validando IF @@TRANCOUNT > 0), ya que si algo falla la transacción queda abierta y bloquea las tablas.",
    )]


def _del_script(hallazgo: Hallazgo) -> Hallazgo:
    """Los textos heredados dicen «procedimiento»: en un script dicen «script»."""
    hallazgo.mensaje = (hallazgo.mensaje.replace("dentro del procedimiento", "dentro del script")
                        .replace("del procedimiento", "del script").replace("el procedimiento", "el script")
                        .replace("un procedimiento", "un script").replace("Los procedimientos", "Los scripts"))
    return hallazgo


def verificar_script(texto_sql: str) -> List[Hallazgo]:
    texto = texto_sql or ""
    limpio = _tapar(_tapar(texto, _COMENTARIOS), _TEXTOS)
    hallazgos = [_del_script(h) for h in verificar_procedimiento_normal(texto, es_script=True)
                 if h.regla not in _NO_APLICA and not h.regla.startswith(_NO_APLICA_PREFIJOS)]
    hallazgos += _validar_rollback(texto, limpio)
    hallazgos += _validar_sin_transaccion(texto, limpio)
    hallazgos += _validar_tablas_sin_esquema(texto, limpio)
    hallazgos += _validar_insert_sin_columnas(texto, limpio)
    return [h for h in hallazgos
            if h.regla in SE_REVISA_EN_SCRIPTS and REGLAS_PROCEDIMIENTOS_NORMALES[h.regla].activo]
