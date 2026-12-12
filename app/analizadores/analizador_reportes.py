# -*- coding: utf-8 -*-
"""Reglas de buenas prácticas para procedimientos almacenados de reportes."""

import re
from typing import Dict, List, Optional, Set, Tuple

from app.analizadores.varchar_max_html import (arma_html, convierte_xml_json_html, nombre_de_html, prefijo_json,
                                               sentencia_de as _sentencia_varchar)
from app.analizadores.collate_temporales import MENSAJE_COLLATE_DATABASE_DEFAULT, collate_agrupado
from app.analizadores.create_or_alter import create_or_alter
from app.analizadores.dependencia_bi import dependencia_bi
from app.analizadores.numero_comparado_con_texto import numero_comparado_con_texto
from app.analizadores.encabezado import (
    alter_de_un_procedimiento_nuevo, create_de_un_procedimiento_existente, encabezado_observado, mensaje_nombre_encabezado_distinto,
    nombre_del_encabezado_distinto,
)
# Casos válidos compartidos con Procedimientos (una sola copia; usuaria, 1 dic.: «eso debería estar también en reporte»).
from app.analizadores.excepciones_compartidas import en_tabla_para_descartar, raiserror_informativo, tablas_para_descartar, va_a_columna_json
from app.analizadores.esquema_entre_bases import esquemas_omitidos
from app.analizadores.agrupar_casos import Plantilla, accion_del_primero, agrupar_casos
from app.analizadores.nombre_de_tabla import tablas_unicas
from app.analizadores.plantillas_agrupadas import PLANTILLA_COLLATE_DATABASE_DEFAULT, PLANTILLA_ESQUEMA_ENTRE_BASES
from app.analizadores.indice_forzado import indice_forzado_agrupado
from app.analizadores.select_estrella import (
    REGLA_EXISTS as REGLA_SELECT_EN_EXISTS, en_exists, mensaje_select_estrella_en_exists, select_estrella_en_exists,
    estrellas_tras_coma, marcar as marcar_select_estrella, unir_select_estrella,
)
from app.analizadores.caracteres_danados import caracteres_danados
from app.analizadores.variables_sin_uso import (
    mensaje_variables_de_tabla_llenadas, mensaje_variables_de_tabla_sin_uso, variables_de_tabla_llenadas,
    variables_de_tabla_sin_uso,
)
from app.analizadores.temporal_sin_uso import temporal_sin_uso_agrupado
from app.analizadores.temporales_sin_crear import (
    temporales_externas, temporales_por_validar, temporales_sin_crear,
)
from app.analizadores.comentarios_codigo import codigo_comentado_agrupado
from app.analizadores.comentarios_prueba import es_bloque_de_prueba, nombre_del_procedimiento
from app.analizadores.left_like import condicion_de_left, left_reemplazable_por_like
from app.analizadores.hints_compartidos import (
    HINTS_BLOQUEO_NUEVOS, QUE_HACE_EL_AISLAMIENTO, hint_en_temporal, niveles_de_aislamiento,
)
from app.analizadores.drop_table_if_exists import (
    eliminaciones_con_procedimiento, mensaje_drop_if_exists, mensaje_eliminacion_con_procedimiento,
    validaciones_antes_de_drop,
)
from app.analizadores.openjson_collate import collates_en_openjson, dentro_de_openjson, mensaje_collate_openjson
from app.analizadores.sql_order_by import order_by_por_posicion
from app.analizadores.parametros_prefijo import (
    mensaje_parametros_sin_prefijo, mensaje_variables_sin_prefijo, parametros_sin_prefijo, variables_sin_prefijo,
)
from app.analizadores.sql_parentesis import expresion_antes, sin_parentesis_cerrados
from app.analizadores.variables_sin_uso import mensaje_variables_sin_uso, variables_sin_uso
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.reglas.reglas_reportes import REGLAS_REPORTES


_IDENTIFICADOR = r"(?:\[[^\]]+\]|[#@]?[A-Za-z_][\w$#]*)"
_TIPOS_TEXTO = r"(?:N?VARCHAR|N?CHAR|TEXT|NTEXT)\b"
_HINTS_PROHIBIDOS = (
    r"\bOPTION\s*\([^)]*\)|\bDBCC\b|\bFORCESEEK\b|\bFORCESCAN\b|\bFORCE\s+ORDER\b|\bRECOMPILE\b|"
    r"\bNOEXPAND\b|\b(?:LOOP|HASH|MERGE|REMOTE)\s+JOIN\b|"
    r"\bOPTIMIZE\s+FOR\b|\bMAXDOP\b|\bFAST\s+\d+|\bUSE\s+PLAN\b|\bKEEP(?:FIXED)?\s+PLAN\b|\bQUERYTRACEON\b|"
    r"\bSET\s+FORCEPLAN\s+ON\b"
)
# Hints de bloqueo: no cambian el plan, cambian cómo se bloquean las filas
# leídas. Cada uno con lo que hace, para explicarlo en el mensaje.
_HINTS_BLOQUEO = {
    "UPDLOCK": "bloquea las filas leídas como si se fueran a actualizar y las mantiene bloqueadas hasta que "
               "termina la transacción",
    "HOLDLOCK": "mantiene bloqueadas las filas leídas hasta que termina la transacción, como el aislamiento "
                "SERIALIZABLE",
    "SERIALIZABLE": "mantiene bloqueadas las filas leídas hasta que termina la transacción",
    "REPEATABLEREAD": "mantiene bloqueadas las filas leídas hasta que termina la transacción",
    "XLOCK": "toma un bloqueo exclusivo sobre las filas leídas",
    "TABLOCKX": "toma un bloqueo exclusivo sobre toda la tabla",
    "TABLOCK": "bloquea toda la tabla en lugar de solo las filas leídas",
    "PAGLOCK": "obliga al motor a bloquear páginas completas",
    "ROWLOCK": "obliga al motor a bloquear fila por fila",
    "READPAST": "salta las filas que otro proceso tiene bloqueadas",
    **HINTS_BLOQUEO_NUEVOS,
}
_PATRON_BLOQUEO = re.compile(r"\b(" + "|".join(_HINTS_BLOQUEO) + r")\b", re.IGNORECASE)
# Palabras que pueden ir antes de un hint de bloqueo dentro del mismo paréntesis.
_HINTS_DE_TABLA = set(_HINTS_BLOQUEO) | {
    "NOLOCK", "READUNCOMMITTED", "READCOMMITTED", "FORCESEEK", "FORCESCAN", "NOEXPAND", "NOWAIT",
}
_CATALOGOS_PROHIBIDOS = r"(?:sys|information_schema)\.(?!sp_|xp_)[A-Za-z_][\w$]*"
_PALABRAS_SQL_COMENTADAS = r"SELECT|INSERT|UPDATE|DELETE|MERGE|EXEC(?:UTE)?|DECLARE|CREATE|ALTER|DROP"
_SQL_DINAMICO = r"\b(?:sp_executesql\b|EXEC(?:UTE)?\s*(?:\(\s*)?(?:N?['\"]|@))"
# Uso de JSON o XML: justifica un VARCHAR(MAX).
_USO_JSON_XML = re.compile(
    r"\bFOR\s+(?:JSON|XML)\b|\bOPENJSON\s*\(|\bJSON_(?:VALUE|QUERY|MODIFY)\s*\(|\bISJSON\s*\(|"
    r"\bOPENXML\s*\(|\bAS\s+XML\b|\bCONVERT\s*\(\s*XML\b|\.(?:value|nodes|query|exist)\s*\(",
    re.IGNORECASE,
)


def _linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


def _hallazgo(texto: str, posicion: int, regla: str, mensaje: str) -> Hallazgo:
    """Hallazgo con la severidad definida en el catálogo de reglas de reportes."""
    return Hallazgo(
        linea=_linea(texto, posicion),
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(REGLAS_REPORTES[regla].severidad),
        regla=regla,
        mensaje=mensaje,
    )


def _quitar_comentarios(texto: str, vaciar_textos: bool = True) -> str:
    """
    Reemplaza por espacios los comentarios y el contenido de los textos ('...'),
    conservando las comillas, los saltos de línea y las posiciones. Se recorre
    una sola vez para que un '--' dentro de un texto no se tome como comentario
    y un 'SELECT * FROM sys.objects' escrito como texto no dispare reglas. El
    SQL dinámico (N'SELECT ...' asignado o ejecutado) sí se conserva: es código.
    """
    salida = list(texto)
    i, n = 0, len(texto)
    while i < n:
        if texto.startswith("--", i):
            fin = texto.find("\n", i)
            fin = n if fin < 0 else fin
            salida[i:fin] = " " * (fin - i)
            i = fin
        elif texto.startswith("/*", i):
            fin = texto.find("*/", i + 2)
            fin = n if fin < 0 else fin + 2
            salida[i:fin] = [c if c == "\n" else " " for c in texto[i:fin]]
            i = fin
        elif texto[i] == "'":
            j = i + 1
            while j < n:
                if texto[j] == "'":
                    if texto.startswith("''", j):
                        j += 2
                        continue
                    break
                j += 1
            if vaciar_textos and not _es_sql_dinamico(texto, i, texto[i + 1:j]):
                salida[i + 1:j] = [c if c == "\n" else " " for c in texto[i + 1:j]]
            i = j + 1
        else:
            i += 1
    return "".join(salida)


# Un texto es SQL dinámico si se asigna a una variable, se concatena o se pasa
# a EXEC / sp_executesql, y además contiene una consulta.
_ANTES_DE_SQL_DINAMICO = re.compile(r"(?:=|\+|\bEXEC(?:UTE)?\s*\(?|\bsp_executesql)\s*N?$", re.IGNORECASE)
_CONTENIDO_SQL = re.compile(r"\b(?:SELECT|FROM|JOIN|INSERT|UPDATE|DELETE|MERGE)\b", re.IGNORECASE)


def _es_sql_dinamico(texto: str, comilla: int, contenido: str) -> bool:
    """Indica si el texto que abre en `comilla` es código SQL dinámico (se revisa como código)."""
    return bool(_ANTES_DE_SQL_DINAMICO.search(texto[max(0, comilla - 40):comilla])
                and _CONTENIDO_SQL.search(contenido))


def _es_temporal(nombre: str) -> bool:
    limpio = nombre.strip("[]")
    return limpio.startswith("#") or limpio.startswith("@")


def _nombre_tabla(match: re.Match[str]) -> str:
    return match.group(2).strip()


def _esta_en_update(limpio: str, posicion: int) -> bool:
    """Indica si la referencia pertenece al FROM/JOIN de un UPDATE."""
    inicio_sentencia = max(
        limpio.rfind(";", 0, posicion),
        limpio.rfind("BEGIN", 0, posicion),
    ) + 1
    prefijo = limpio[inicio_sentencia:posicion]
    return bool(re.search(r"(?<![\w@#$])UPDATE\b", prefijo, re.IGNORECASE))


# Palabras que pueden seguir al nombre de una tabla y que no son un alias.
_NO_ALIAS = (
    "WITH|ON|WHERE|INNER|LEFT|RIGHT|FULL|CROSS|OUTER|JOIN|GROUP|ORDER|UNION|EXCEPT|"
    "INTERSECT|HAVING|OPTION|SET|FOR|INTO|PIVOT|UNPIVOT|APPLY|AND|OR|WHEN|THEN|ELSE|END"
)
# Tras la tabla: alias opcional (con o sin AS) y el hint WITH(NOLOCK) o (NOLOCK).
_ALIAS_Y_NOLOCK = re.compile(
    rf"(?:\s+(?:AS\s+)?(?!(?:{_NO_ALIAS})\b)[A-Za-z_][\w$#]*)?"
    r"\s*(?:WITH\s*)?\(\s*(?:NOLOCK|READUNCOMMITTED)\b",
    re.IGNORECASE,
)


def _tabla_del_alias(limpio: str, alias: str) -> str:
    """Tabla a la que apunta un alias en un FROM o JOIN (dbo.Cliente c → dbo.Cliente); si no, el alias."""
    match = re.search(
        rf"(?<![\w@#$])(?:FROM|JOIN)\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})\s+(?:AS\s+)?{re.escape(alias)}\b",
        limpio, re.IGNORECASE,
    )
    return match.group(1).strip() if match else alias


# Lo que cierra una sentencia (fuera de paréntesis): «;», GO o el inicio de otra sentencia.
_FIN_DE_SENTENCIA = re.compile(
    r"\(|\)|;|(?<![\w@#$])(?:CASE|GO|INSERT|UPDATE|DELETE|MERGE|TRUNCATE|CREATE|ALTER|DROP|DECLARE|EXEC|EXECUTE|IF|ELSE|"
    r"WHILE|BEGIN|END|RETURN|PRINT|SELECT|UNION|WITH)\b",
    re.IGNORECASE,
)


def _fin_de_sentencia(limpio: str, desde: int) -> int:
    """Dónde termina la sentencia que sigue en `desde`; sirve aunque el código no use «;»."""
    nivel = 0
    # Dentro de un CASE, su ELSE y su END no cierran la sentencia (UPDATE R SET x = CASE ... END FROM #T R).
    casos_abiertos = 0
    for token in _FIN_DE_SENTENCIA.finditer(limpio, desde):
        palabra = token.group(0).upper()
        if token.start() and limpio[token.start() - 1] in "@#[.":
            continue  # una variable, temporal o columna que se llama así (R.[End], @End), no la palabra clave
        if palabra == "CASE":
            casos_abiertos += 1
        elif palabra == "END" and casos_abiertos:
            casos_abiertos -= 1
        elif palabra == "ELSE" and casos_abiertos:
            continue
        elif token.group(0) == "(":
            nivel += 1
        elif token.group(0) == ")":
            nivel -= 1
            if nivel < 0:
                return token.start()
        elif nivel == 0:
            return token.start()
    return len(limpio)


def _tabla_del_alias_en(limpio: str, desde: int, alias: str) -> str:
    """Tabla del alias según el FROM/JOIN de la misma sentencia (DELETE A FROM #Saldo A → #Saldo)."""
    return _tabla_del_alias(limpio[desde:_fin_de_sentencia(limpio, desde)], alias)


def _tabla_de_la_cte(limpio: str, nombre: str) -> Optional[str]:
    """Primera tabla del FROM de la CTE (WITH CTE AS (SELECT ... FROM #Saldo) → #Saldo)."""
    definicion = re.search(rf"(?:\bWITH|,)\s*{re.escape(nombre)}\s*(?:\([^)]*\))?\s+AS\s*\(", limpio, re.IGNORECASE)
    if not definicion:
        return None
    nivel, fin = 1, len(limpio)
    for i in range(definicion.end(), len(limpio)):
        nivel += {"(": 1, ")": -1}.get(limpio[i], 0)
        if nivel == 0:
            fin = i
            break
    tabla = re.search(rf"\bFROM\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})",
                      limpio[definicion.end():fin], re.IGNORECASE)
    return tabla.group(1).strip() if tabla else None


def _nombres_cte(limpio: str) -> Set[str]:
    """Nombres definidos con WITH nombre AS (...): no son tablas físicas."""
    return {
        nombre.lower()
        for nombre in re.findall(
            r"(?:\bWITH|,)\s*([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s+AS\s*\(", limpio, re.IGNORECASE
        )
    }


def _validar_nolock(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    patron = re.compile(
        # Sin @, # ni $ delante: @From o @Join son variables, no la palabra FROM o JOIN (usuaria, 17 nov.).
        rf"(?<![\w@#$])(FROM|JOIN)\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})(?![\w$#.\]])",
        re.IGNORECASE,
    )
    ctes = _nombres_cte(limpio)
    for match in patron.finditer(limpio):
        # Función de tabla o subconsulta (nombre seguido de "(" que no es un hint).
        if re.match(r"\s*\((?!\s*(?:NOLOCK|READUNCOMMITTED)\b)", limpio[match.end():], re.IGNORECASE):
            continue
        tabla = _nombre_tabla(match)
        tiene_nolock = bool(_ALIAS_Y_NOLOCK.match(limpio, match.end()))
        if _es_temporal(tabla):
            if tiene_nolock:
                hallazgo = _hallazgo(
                    texto,
                    match.start(2),
                    "NOLOCK_EN_TABLA_TEMPORAL",
                    f"Se identificó que la tabla temporal {tabla} tiene WITH(NOLOCK). Se recomienda retirarlo, "
                    f"ya que la tabla temporal solo existe en la sesión del reporte y no genera bloqueos con otros procesos.",
                )
                hallazgo.elemento = tabla
                hallazgos.append(hallazgo)
            continue
        if (tabla.strip("[]").lower() in ctes or re.match(_CATALOGOS_PROHIBIDOS, tabla, re.IGNORECASE)
                or _esta_en_update(limpio, match.start())):
            continue
        if not tiene_nolock:
            hallazgo = _hallazgo(texto, match.start(2), "TABLA_FISICA_SIN_NOLOCK", _mensaje_sin_nolock([tabla]))
            hallazgo.elemento = tabla
            hallazgos.append(hallazgo)
    return hallazgos


def _validar_hints(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for match in re.finditer(_HINTS_PROHIBIDOS, limpio, re.IGNORECASE):
        # MAXRECURSION tampoco se permite, pero va con su propio título.
        es_maxrecursion = "MAXRECURSION" in match.group(0).upper()
        hallazgo = _hallazgo(
            texto,
            match.start(),
            "MAXRECURSION_PROHIBIDO" if es_maxrecursion else "HINT_PLAN_PROHIBIDO",
            f"Se identificó el uso de '{match.group(0)}', que le indica al motor de base de datos cómo ejecutar "
            f"la consulta. Se recomienda retirarlo, ya que no está permitido forzar al motor y es el optimizador "
            f"quien decide el mejor plan de ejecución.",
        )
        hallazgo.elemento = " ".join(match.group(0).split())
        hallazgos.append(hallazgo)
    return hallazgos


def _validar_indice_forzado(texto: str, limpio: str) -> List[Hallazgo]:
    """WITH (INDEX(IX_...)): obliga al motor a usar un índice. Una observación con todos (opción A, 7 nov.)."""
    agrupado = indice_forzado_agrupado(limpio, lambda posicion: _linea(texto, posicion))
    if not agrupado:
        return []
    posicion, mensaje, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "INDICE_FORZADO", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # «Ver en el código» recorre cada índice
    return [hallazgo]


def _validar_hints_bloqueo(texto: str, sin_comentarios: str) -> List[Hallazgo]:
    """UPDLOCK, HOLDLOCK, TABLOCK...: en un reporte bloquean a los procesos que registran operaciones."""
    hallazgos = []
    for match in _PATRON_BLOQUEO.finditer(sin_comentarios):
        # Solo dentro del paréntesis de hints de una tabla: WITH (NOLOCK, UPDLOCK) o (UPDLOCK).
        abre = sin_comentarios.rfind("(", 0, match.start())
        previo = sin_comentarios[abre + 1:match.start()] if abre >= 0 else None
        if previo is None or not re.fullmatch(r"[\sA-Za-z,]*", previo):
            continue
        if any(palabra.upper() not in _HINTS_DE_TABLA for palabra in re.findall(r"[A-Za-z]+", previo)):
            continue
        if hint_en_temporal(sin_comentarios, abre):
            continue  # en una temporal o variable de tabla no bloquea a otros procesos
        grupo = 1
        hint = match.group(grupo).upper()
        if hint == "READPAST":
            accion = ("Se recomienda retirarlo y usar WITH(NOLOCK), ya que el reporte podría dejar fuera "
                      "registros sin avisar.")
        else:
            accion = ("Se recomienda retirarlo y usar WITH(NOLOCK), ya que un reporte solo consulta datos y "
                      "bloquear filas detiene a los procesos que están registrando operaciones.")
        hallazgo = _hallazgo(
            texto, match.start(grupo), "HINT_BLOQUEO_PROHIBIDO",
            f"Se identificó el uso de '{hint}', que {_HINTS_BLOQUEO[hint]}. {accion}",
        )
        hallazgo.elemento, hallazgo.detalle = hint, _HINTS_BLOQUEO[hint]
        hallazgos.append(hallazgo)
    for posicion, instruccion in niveles_de_aislamiento(sin_comentarios):
        hallazgo = _hallazgo(
            texto, posicion, "HINT_BLOQUEO_PROHIBIDO",
            f"Se identificó el uso de '{instruccion}', que {QUE_HACE_EL_AISLAMIENTO}. Se recomienda retirarlo y "
            f"usar WITH(NOLOCK), ya que un reporte solo consulta datos y bloquear filas detiene a los procesos que "
            f"están registrando operaciones.",
        )
        hallazgo.elemento, hallazgo.detalle = instruccion, QUE_HACE_EL_AISLAMIENTO
        hallazgos.append(hallazgo)
    return hallazgos


def _validar_select_estrella_en_exists(texto: str, limpio: str) -> List[Hallazgo]:
    """«Reemplazar SELECT * por SELECT 1» (bajo; usuaria, 7 dic.): todos los EXISTS (SELECT * …) en una observación."""
    casos = select_estrella_en_exists(limpio)
    if not casos:
        return []
    hallazgo = _hallazgo(texto, casos[0][0], REGLA_SELECT_EN_EXISTS,
                         mensaje_select_estrella_en_exists([(tabla, negado) for _, tabla, negado in casos]))
    if len(casos) > 1:
        hallazgo.lineas = sorted({_linea(texto, posicion) for posicion, _, _ in casos})
    return [hallazgo]


def _validar_comentarios_codigo(texto: str) -> List[Hallazgo]:
    """«Código comentado sin uso»: una sola observación con sus líneas y el texto de la usuaria (8 nov.)."""
    agrupado = codigo_comentado_agrupado(texto, lambda posicion: _linea(texto, posicion), opciones_set=True)
    if not agrupado:
        return []
    posicion, mensaje, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "CODIGO_SQL_COMENTADO", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # «Ver en el código» recorre cada línea
    return [hallazgo]


def _validar_tablas_temporales(texto: str, limpio: str) -> List[Hallazgo]:
    """Columnas de texto de tablas temporales (#T) y variables de tabla (@T) sin COLLATE: una sola observación,
    agrupada por tabla, igual que en Negocio (pedido de la usuaria, 7 nov.)."""
    agrupado = collate_agrupado(limpio, lambda posicion: _linea(texto, posicion), tablas_para_descartar(limpio))
    if not agrupado:
        return []
    posicion, mensaje, grupos, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "TEMPORAL_TEXTO_SIN_COLLATE", mensaje)
    hallazgo.grupos, hallazgo.lineas = grupos, lineas
    return [hallazgo]


def _validar_sentencias(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    reglas = [
        (
            # Una palabra con @, # o $ delante es una variable (@Into, @From…), no una instrucción (usuaria, 17 nov.).
            r"(?is)(?<![\w@#$])(?P<pos>SELECT)\b"
            r"(?:(?!(?<![\w@#$])(?:SELECT|INSERT|MERGE|OUTPUT|FROM|UPDATE|DELETE|FETCH)\b|;).)*?"
            r"(?<![\w@#$])INTO\s+(?P<tabla>[#\w\[\].]+)",
            "SELECT_INTO_PROHIBIDO",
            lambda m: (
                f"Se identificó el uso de SELECT INTO para crear la tabla "
                f"{'temporal ' if m.group('tabla').startswith('#') else ''}{m.group('tabla')}. Se recomienda "
                f"definir su estructura mediante CREATE TABLE e insertar los datos posteriormente con INSERT INTO."
            ),
        ),
        (
            rf"\bSELECT\s+(?:ALL\s+|DISTINCT\s+)?(?:TOP\s*(?:\(\s*[\w@]+\s*\)|\d+)\s*(?:PERCENT\s+)?(?:WITH\s+TIES\s+)?)?"
            rf"\*(?:\s+INTO\s+[#\w\[\].]+)?(?:\s+FROM\s+(?P<tabla>{_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})(?P<funcion>\s*\()?)?",
            "SELECT_ESTRELLA_PROHIBIDO",
            lambda m: _mensaje_select_estrella(m.group("tabla"), bool(m.group("funcion"))),
        ),
        (
            r"(?<![\w.])(?P<alias>[A-Za-z_]\w*)\s*\.\s*\*(?=\s*(?:,|\bFROM\b|\bINTO\b))",
            "SELECT_ESTRELLA_PROHIBIDO",
            lambda m: _mensaje_select_estrella(_tabla_del_alias_en(limpio, m.start(), m.group("alias")), False, f"{m.group('alias')}.*"),
        ),
        (
            # IN (SELECT ...) es una subconsulta: puede devolver varias filas, no es un solo valor.
            r"(?P<no>\bNOT\s+)?\bIN\s*\((?!\s*(?:SELECT|WITH)\b)\s*(?P<valor>[^,()]+?)\s*\)",
            "IN_CON_UN_SOLO_VALOR",
            lambda m: (
                f"Se identificó el uso de {'NOT IN' if m.group('no') else 'IN'} para comparar un único valor. "
                f"Se recomienda utilizar el operador {'<>' if m.group('no') else '='} cuando se compara un solo "
                f"valor (ej.: WHERE {_columna_antes(limpio, m.start())} {'<>' if m.group('no') else '='} "
                f"{texto[m.start('valor'):m.end('valor')]})."
            ),
        ),
        (
            _CATALOGOS_PROHIBIDOS,
            "CATALOGO_SISTEMA_PROHIBIDO",
            lambda m: (
                f"Se identificó una consulta a tablas internas de SQL Server ({m.group(0)}). Se recomienda "
                f"consultar solo tablas del negocio, ya que en los reportes no está permitido acceder a las "
                f"tablas internas del motor."
            ),
        ),
    ]
    # Para SELECT INTO las subconsultas entre paréntesis no cuentan (mismo largo, las posiciones valen):
    # SELECT (SELECT MAX(n) FROM B) AS nMax INTO #C sigue siendo un SELECT INTO.
    sin_subconsultas = sin_parentesis_cerrados(limpio)
    for patron, regla, mensaje in reglas:
        donde = sin_subconsultas if regla == "SELECT_INTO_PROHIBIDO" else limpio
        for match in re.finditer(patron, donde, re.IGNORECASE):
            # SELECT * sobre sys.objects...: ya lo marca «Catálogo de sistema prohibido».
            if regla == "SELECT_ESTRELLA_PROHIBIDO" and "tabla" in match.re.groupindex and match.group("tabla") \
                    and re.match(_CATALOGOS_PROHIBIDOS, match.group("tabla"), re.IGNORECASE):
                continue
            # Dentro de un EXISTS es otra observación, en bajo: «Reemplazar SELECT * por SELECT 1» (usuaria, 7 dic.).
            if regla == "SELECT_ESTRELLA_PROHIBIDO" and "tabla" in match.re.groupindex and en_exists(donde, match.start()):
                continue
            # Si el patrón marca con "pos" el elemento que causa el hallazgo, la línea es la suya.
            posicion = match.start("pos") if "pos" in match.re.groupindex else match.start()
            hallazgo = _hallazgo(texto, posicion, regla, mensaje(match))
            # Para agrupar: la tabla (o función) a la que se refiere.
            if regla == "SELECT_INTO_PROHIBIDO":
                hallazgo.elemento = match.group("tabla")
            elif regla == "CATALOGO_SISTEMA_PROHIBIDO":
                hallazgo.elemento = " ".join(match.group(0).split())
            elif regla == "IN_CON_UN_SOLO_VALOR":
                hallazgo.operador = "NOT IN" if match.group("no") else "IN"
            elif regla == "SELECT_ESTRELLA_PROHIBIDO":
                hallazgo.elemento = _objeto_select_estrella(match, limpio)
                if "alias" in match.re.groupindex:
                    marcar_select_estrella(hallazgo, _tabla_del_alias_en(limpio, match.start(), match.group("alias")))
                else:
                    marcar_select_estrella(hallazgo, match.group("tabla"), bool(match.group("funcion")))
            hallazgos.append(hallazgo)
    return hallazgos


def _columna_antes(limpio: str, posicion: int) -> str:
    """Columna o función que se compara con IN (c.cEstado, UPPER(cRhCod)); nEstado si no se reconoce."""
    expresion = expresion_antes(limpio, posicion)
    return re.sub(r"\s+", " ", expresion[1]) if expresion else "nEstado"


def _objeto_select_estrella(match: re.Match, limpio: str) -> str:
    if "alias" in match.re.groupindex:
        return f"tabla {_tabla_del_alias_en(limpio, match.start(), match.group('alias'))}"
    if match.group("tabla"):
        return f"{'función' if match.group('funcion') else 'tabla'} {match.group('tabla')}"
    return "consulta sin tabla identificada"


def _mensaje_select_estrella(objeto: Optional[str], es_funcion: bool, forma: str = "SELECT *") -> str:
    """Texto de la usuaria: «Se identificó el uso de SELECT * sobre la tabla …»."""
    if not objeto:
        problema = (f"Se identificó el uso de {forma}, que obtiene todas las columnas de la consulta, aunque no "
                    f"todas sean necesarias.")
    elif es_funcion:
        problema = (f"Se identificó el uso de {forma} sobre la función {objeto}, que obtiene todas las columnas "
                    f"que devuelve, aunque no todas sean necesarias.")
    else:
        problema = (f"Se identificó el uso de {forma} sobre la tabla {objeto}, que obtiene todas las columnas de "
                    f"la tabla, aunque no todas sean necesarias.")
    return (f"{problema} Se recomienda especificar únicamente las columnas requeridas para evitar la lectura de "
            f"datos innecesarios y mejorar el rendimiento de la consulta.")


def _validar_modificaciones_fisicas(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    patron = re.compile(
        rf"(?<![\w@#$])(UPDATE|INSERT(?:\s+INTO)?|DELETE(?:\s+FROM)?|MERGE(?:\s+INTO)?|TRUNCATE\s+TABLE)\s+"
        rf"(?!(?:INTO|FROM|SET|JOIN|STATISTICS)\b)({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})",
        re.IGNORECASE,
    )
    ctes = _nombres_cte(limpio)
    for match in patron.finditer(limpio):
        tabla = match.group(2).strip()
        if "." not in tabla and not _es_temporal(tabla):
            # UPDATE c ... FROM dbo.Cliente c: el objetivo es el alias de una tabla del FROM de esa sentencia.
            tabla = _tabla_del_alias_en(limpio, match.end(), tabla)
        if tabla.lower() in ctes:
            # UPDATE de una CTE: se modifica la tabla de la que sale la CTE.
            base = _tabla_de_la_cte(limpio, tabla)
            if base is None or _es_temporal(base):
                continue
            tabla = f"{base} (mediante la CTE {tabla})"
        # «INSERT MovCap» e «INSERT INTO MOVCAP» son la misma operación sobre la misma tabla (usuaria, 11 dic.).
        operacion = " ".join(match.group(1).upper().split())
        operacion = {"INSERT": "INSERT INTO", "DELETE": "DELETE FROM", "MERGE": "MERGE INTO"}.get(operacion, operacion)
        if not _es_temporal(tabla):
            hallazgos.append(_con_elemento(_hallazgo(
                texto,
                match.start(2),
                "MODIFICACION_TABLA_FISICA",
                f"Se identificó que el reporte modifica la tabla {tabla} con {operacion}. "
                # «Qué hacer» con el texto de la usuaria (13 nov.; política del DBA).
                f"Se recomienda gestionar este cambio con el equipo de Proyectos, ya que el área de Gestión de "
                f"Datos debe limitarse a realizar consultas de información y no crear ni modificar tablas dentro de "
                f"las bases de datos.",
            ), tabla, operacion))
    return hallazgos


def _validar_sintaxis_prohibida(texto: str, limpio: str) -> List[Hallazgo]:
    reglas = (
        (_SQL_DINAMICO, "SQL_DINAMICO_PROHIBIDO",
         "Se identificó una consulta armada como texto y ejecutada con EXEC o sp_executesql. Se recomienda "
         "escribir la consulta directamente y usar parámetros, ya que el SQL dinámico no está permitido por "
         "seguridad y expone el reporte a inyección SQL."),
        (r"\bVARBINARY(?:\s*\(\s*(?:MAX|\d+)\s*\))?", "VARBINARY_DOCUMENTO_IDENTIFICADO",
         "Se identificó el uso de VARBINARY, un tipo de dato para guardar archivos o documentos. Se recomienda "
         "no usarlo, ya que la base de datos es solo para datos transaccionales y los documentos se gestionan "
         "en una solución externa (se guarda solo su ruta)."),
    )
    hallazgos = []
    for patron, regla, mensaje in reglas:
        for match in re.finditer(patron, limpio, re.IGNORECASE):
            hallazgos.append(_hallazgo(texto, match.start(), regla, mensaje))
    return hallazgos


def _sentencia(limpio: str, posicion: int) -> str:
    """Sentencia que contiene la posición (entre ';' o GO)."""
    inicio = max(limpio.rfind(";", 0, posicion), limpio.upper().rfind("GO\n", 0, posicion)) + 1
    fin = limpio.find(";", posicion)
    return limpio[inicio:fin if fin >= 0 else len(limpio)]


def _validar_collate_openjson(texto: str, limpio: str) -> List[Hallazgo]:
    """COLLATE en las columnas del WITH de OPENJSON: sobra, toman el COLLATE de la base de datos."""
    return [
        _con_elemento(_hallazgo(texto, posicion, "OPENJSON_COLLATE_INNECESARIO", mensaje_collate_openjson(columnas)),
                      ", ".join(columnas))
        for posicion, columnas in collates_en_openjson(limpio)
    ]


def _validar_drop_table_if_exists(texto: str) -> List[Hallazgo]:
    """IF OBJECT_ID('tempdb..#T') IS NOT NULL DROP TABLE #T: se escribe DROP TABLE IF EXISTS #T."""
    casos = validaciones_antes_de_drop(texto)
    if not casos:
        return []
    lineas = [_linea(texto, posicion) for posicion, _, _ in casos]
    hallazgo = _hallazgo(texto, casos[0][0], "DROP_TABLE_CON_VALIDACION", mensaje_drop_if_exists(casos))
    if len(casos) > 1:
        hallazgo.lineas = sorted(set(lineas))  # para recorrerlas con la barra «1 de N»
    return [hallazgo]


def _validar_eliminacion_temporal_con_procedimiento(texto: str) -> List[Hallazgo]:
    """EXEC PA_NET_EliminaTablaTemporal 'TEMPDB.dbo.#T': se escribe DROP TABLE IF EXISTS #T."""
    casos = eliminaciones_con_procedimiento(texto)
    if not casos:
        return []
    hallazgo = _hallazgo(texto, casos[0][0], "ELIMINACION_TEMPORAL_CON_PROCEDIMIENTO",
                         mensaje_eliminacion_con_procedimiento(casos))
    lineas = sorted({_linea(texto, posicion) for posicion, _, _ in casos})
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # para recorrerlas con la barra «1 de N»
    return [hallazgo]


def _validar_varchar_max(texto: str, limpio: str) -> List[Hallazgo]:
    """VARCHAR(MAX) solo se permite para guardar JSON o XML, o una lista que se separa con STRING_SPLIT."""
    hallazgos = []
    # Una variable que no se usa ya sale en «Variable sin uso»: se elimina y no hace falta cambiarle el tamaño
    # (usuaria, 21 nov.).
    sin_uso = {variable.lower() for variable, _ in variables_sin_uso(limpio)}
    descartes = tablas_para_descartar(limpio)
    for match in re.finditer(r"\bN?VARCHAR\s*\(\s*MAX\s*\)", limpio, re.IGNORECASE):
        declarado = re.search(r"(@?[A-Za-z_]\w*)\s+(?:AS\s+)?$", limpio[:match.start()])
        nombre = declarado.group(1) if declarado and declarado.group(1).upper() not in {"AS", "CAST", "CONVERT"} else None
        if nombre and nombre.lower() in sin_uso:
            continue
        # Columna de una @T que solo descarta el resultado de un EXEC: nunca se lee (usuaria, 7 dic.).
        if en_tabla_para_descartar(limpio, match.start(), descartes):
            continue
        if nombre:
            usos = re.finditer(rf"(?<![\w@]){re.escape(nombre)}\b", limpio, re.IGNORECASE)
            # Un HTML (cuerpo de un correo, una tabla) también puede ser largo: se justifica igual.
            es_json_xml = re.search(r"json|xml", nombre, re.IGNORECASE) or nombre_de_html(nombre) or prefijo_json(nombre) or (
                nombre.startswith("@") and va_a_columna_json(limpio, nombre)) or any(
                _USO_JSON_XML.search(_sentencia_varchar(limpio, uso.start())) or arma_html(texto, limpio, uso.start())
                for uso in usos
            )
            # Una lista que se separa con STRING_SPLIT (ej.: '205,307,312,...') puede ser larga: ahí se justifica.
            es_lista = re.search(rf"\bSTRING_SPLIT\s*\(\s*{re.escape(nombre)}\b", limpio, re.IGNORECASE)
        else:
            es_json_xml = (_USO_JSON_XML.search(_sentencia_varchar(limpio, match.start()))
                           or arma_html(texto, limpio, match.start())
                           or convierte_xml_json_html(limpio, match.start()))
            es_lista = None
        if es_json_xml or es_lista:
            continue
        tipo = " ".join(match.group(0).upper().split()).replace("( ", "(").replace(" )", ")")
        sujeto = f"que {nombre} se declara como {tipo}" if nombre else f"el uso de {tipo}"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "VARCHAR_MAX_PROHIBIDO",
            f"Se identificó {sujeto} y no guarda JSON, XML ni HTML. Se recomienda definir un tamaño fijo, ya que "
            f"{tipo} solo se permite para JSON, XML o HTML y consume más memoria (ej.: {tipo.replace('MAX', '500')}).",
        ), nombre or tipo, tipo if nombre else None))
    return hallazgos


def _es_creacion_de_procedimiento(limpio: str) -> bool:
    """True si el script crea el procedimiento (CREATE PROCEDURE); False si es un ALTER."""
    return bool(re.search(r"\bCREATE\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\b", limpio, re.IGNORECASE))


def _validar_control_de_flujo(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    # WHILE: solo en procedimientos nuevos; en un ALTER se respeta la lógica existente.
    if _es_creacion_de_procedimiento(limpio):
        for match in re.finditer(r"\bWHILE\b", limpio, re.IGNORECASE):
            hallazgos.append(_hallazgo(
                texto, match.start(), "WHILE_PROHIBIDO",
                "Se identificó un WHILE en un procedimiento nuevo. Se recomienda resolverlo con una sola "
                "consulta que trabaje con todos los registros a la vez, ya que el WHILE procesa uno por uno, "
                "vuelve lento el reporte y puede quedar en un bucle infinito.",
            ))
        # GOTO: igual que el WHILE, solo en procedimientos nuevos (decisión de la usuaria, 1 nov.).
        for match in re.finditer(r"\bGOTO\b\s*(\w*)", limpio, re.IGNORECASE):
            etiqueta = f" hacia la etiqueta {match.group(1)}" if match.group(1) else ""
            hallazgos.append(_con_elemento(_hallazgo(
                texto, match.start(), "GOTO_PROHIBIDO",
                # Texto de la usuaria, igual que en Procedimientos de negocio.
                f"Se identificó una instrucción GOTO{etiqueta}. Se recomienda evitar el uso de GOTO, ya que "
                f"altera el flujo de ejecución y dificulta la lectura, el mantenimiento y la depuración del "
                f"procedimiento. Se sugiere evaluar alternativas de control de flujo.",
            ), match.group(1) or None))
    for match in re.finditer(r"\bRAISERROR\b", limpio, re.IGNORECASE):
        if raiserror_informativo(limpio, match.end()):
            continue  # severidad 0-10: mensaje de avance (WITH NOWAIT), no un error
        hallazgos.append(_hallazgo(
            texto, match.start(), "RAISERROR_USAR_THROW",
            "Se identificó el uso de RAISERROR para gestionar excepciones. Se recomienda emplear THROW como "
            "alternativa moderna para el manejo de errores.",
        ))
    for match in re.finditer(r"\bWAITFOR\s+(?:DELAY|TIME)\b", limpio, re.IGNORECASE):
        hallazgos.append(_hallazgo(
            texto, match.start(), "WAITFOR_DELAY_PROHIBIDO",
            "Se identificó un WAITFOR, que obliga al motor de base de datos a pausar la ejecución. Se recomienda "
            "retirarlo, ya que no está permitido forzar al motor y la pausa retrasa el reporte sin necesidad.",
        ))
    return hallazgos


_BEGIN_TRAN = re.compile(r"\bBEGIN\s+TRAN(?:SACTION)?\b", re.IGNORECASE)
_CIERRE_TRAN = re.compile(r"\b(?:COMMIT|ROLLBACK)(?:\s+(?:TRAN(?:SACTION)?|WORK))?\b", re.IGNORECASE)


def _validar_transacciones(texto: str, limpio: str) -> List[Hallazgo]:
    """Toda transacción abierta necesita su COMMIT (o ROLLBACK); si no, sus bloqueos no se liberan."""
    hallazgos = []
    inicios = list(_BEGIN_TRAN.finditer(limpio))
    cierres = len(_CIERRE_TRAN.findall(limpio))
    # Los BEGIN que sobran (los últimos) son los que quedan sin cerrar.
    for match in inicios[cierres:] if cierres < len(inicios) else []:
        hallazgos.append(_hallazgo(
            texto, match.start(), "TRANSACCION_SIN_CIERRE",
            "Se identificó un BEGIN TRANSACTION sin su COMMIT o ROLLBACK. Se recomienda cerrar la "
            "transacción con COMMIT (y ROLLBACK si ocurre un error), ya que una transacción abierta deja "
            "las tablas bloqueadas para los demás procesos.",
        ))
    return hallazgos


# Acción estándar pegada a la finalidad sin "_": SelEjecucionesDetalle, ConsultarDatos.
_ACCION_PEGADA = re.compile(
    r"(Sel|Upd|Ins|Del|Consultar|Actualizar|Insertar|Eliminar|Select|Update|Insert|Delete)([A-Z]\w*)$"
)
_ABREVIATURA_ACCION = {
    "sel": "Sel", "upd": "Upd", "ins": "Ins", "del": "Del",
    "consultar": "Sel", "select": "Sel", "actualizar": "Upd", "update": "Upd",
    "insertar": "Ins", "insert": "Ins", "eliminar": "Del", "delete": "Del",
}


_ACCIONES_ESTANDAR = {"sel", "upd", "ins", "del"}


def _hallazgo_accion_pegada(texto: str, posicion: int, nombre: str, segmentos: List[str]):
    """Hallazgo si la acción va pegada a la finalidad (PA_Tabla_SelFinalidad); si no, None."""
    if len(segmentos) < 3:
        return None
    pegada = _ACCION_PEGADA.match(segmentos[2])
    if not pegada:
        return None
    accion = _ABREVIATURA_ACCION[pegada.group(1).lower()]
    sugerido = "_".join(["PA", segmentos[1], accion, pegada.group(2)] + [x for x in segmentos[3:] if x])
    return _hallazgo(
        texto, posicion, "PROCEDIMIENTO_ACCION_SIN_SEPARAR",
        f"Se identificó que en el nombre {nombre} la acción {pegada.group(1)} está pegada a la finalidad "
        f"({segmentos[2]}). Se recomienda separarla con un guion bajo, ya que el formato es "
        f"PA_Tabla_Acción_Finalidad (ej.: {sugerido}).",
    )


# Los reportes son del área de Gestión de Datos: PA_GDD_Tabla_Acción_Finalidad.
_AREA_REPORTES = "GDD"


def _pascal(parte: str) -> str:
    return parte[:1].upper() + parte[1:] if parte else parte


def _problemas_nombre_reporte(nombre: str) -> Tuple[List[str], str]:
    """
    Qué no cumple el nombre con PA_GDD_Tabla_Acción_Finalidad y el nombre sugerido.
    Ej.: PA_ProyectoLote_Sel_Cuotas → (['falta el área GDD después de PA_'], 'PA_GDD_ProyectoLote_Sel_Cuotas').
    """
    segmentos = [s for s in nombre.split("_") if s]
    problemas = []
    if segmentos and segmentos[0].upper() == "PA":
        segmentos = segmentos[1:]
    else:
        problemas.append("no empieza con el prefijo PA_")
    if segmentos and segmentos[0].upper() == _AREA_REPORTES:
        segmentos = segmentos[1:]
    elif segmentos and segmentos[0].isupper() and len(segmentos[0]) <= 6:
        problemas.append(f"el área debe ser {_AREA_REPORTES} y no {segmentos[0]}")
        segmentos = segmentos[1:]
    else:
        problemas.append(f"falta el área {_AREA_REPORTES} después de PA_")

    # Acción: separada (Sel) o pegada a la finalidad (SelCuotas).
    # También escrita completa (Consultar → Sel, Actualizar → Upd).
    posicion = next((i for i, s in enumerate(segmentos) if s.lower() in _ABREVIATURA_ACCION), None)
    pegada = None
    if posicion is None:
        posicion = next((i for i, s in enumerate(segmentos) if _ACCION_PEGADA.match(s)), None)
        if posicion is not None:
            pegada = _ACCION_PEGADA.match(segmentos[posicion])
    if posicion is None:
        problemas.append("no indica la acción (Sel, Upd, Ins o Del)")
        tabla, accion, finalidad = segmentos[:1], "Sel", segmentos[1:]
    else:
        tabla, finalidad = segmentos[:posicion], segmentos[posicion + 1:]
        accion = _ABREVIATURA_ACCION[(pegada.group(1) if pegada else segmentos[posicion]).lower()]
        if pegada:
            problemas.append(f"la acción {pegada.group(1)} está pegada a la finalidad ({segmentos[posicion]})")
            finalidad = [pegada.group(2)] + finalidad
        if not tabla:
            problemas.append("falta la tabla antes de la acción")
        elif len(tabla) > 1:
            problemas.append(f"la tabla está separada con guion bajo ({'_'.join(tabla)})")
        if not pegada and segmentos[posicion] != accion:
            problemas.append(f"la acción se escribe {accion}")
    if not finalidad:
        problemas.append("falta la finalidad después de la acción")
    sugerido = "_".join(
        ["PA", _AREA_REPORTES, "".join(_pascal(t) for t in tabla) or "Tabla", accion]
        + ["".join(_pascal(f) for f in finalidad) or "Finalidad"]
    )
    return problemas, sugerido


# Partes de PA_GDD_Tabla_Acción_Finalidad, en orden (para decir cuál tiene la mayúscula mal).
_PARTES_DEL_NOMBRE = ("el prefijo", "el área", "la tabla", "la acción", "la finalidad")


def _validar_accion_del_nombre(texto: str, limpio: str) -> List[Hallazgo]:
    """
    Al crear el reporte, el nombre sigue PA_GDD_Tabla_Acción_Finalidad (área de Gestión de Datos).
    En un ALTER no se revisa: el objeto ya existe.
    """
    match = re.search(
        rf"\bCREATE\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})",
        limpio, re.IGNORECASE,
    )
    if not match:
        return []
    nombre = match.group(1).split(".")[-1].strip().strip("[]")
    problemas, sugerido = _problemas_nombre_reporte(nombre)
    if not problemas:
        return []
    if nombre.lower() == sugerido.lower():
        # Solo difieren mayúsculas o minúsculas (sel → Sel): no afecta a SQL Server, va en bajo y se señala
        # la parte mal escrita (pedido de la usuaria, 8 nov.).
        # «la acción está escrita como «sel» en lugar de «Sel»»; con dos partes: «… y la tabla como «x» en lugar de «X»».
        partes = []
        for i, (original, correcta) in enumerate(zip(nombre.split("_"), sugerido.split("_"))):
            if original == correcta:
                continue
            parte = _PARTES_DEL_NOMBRE[min(i, len(_PARTES_DEL_NOMBRE) - 1)]
            # Solo la primera lleva «está escrito/a»: «la acción está escrita como … y el área como …».
            verbo = "" if partes else ("está escrito " if parte.startswith("el ") else "está escrita ")
            partes.append(f"{parte} {verbo}como «{original}» en lugar de «{correcta}»")
        hallazgo = _hallazgo(
            texto, match.start(1), "REPORTE_NOMBRE_FUERA_DEL_ESTANDAR",
            f"Se identificó que en el nombre del procedimiento {' y '.join(partes)}. Se recomienda renombrarlo "
            f"como {sugerido}.",
        )
        hallazgo.severidad = Severidad.BAJO
        return [hallazgo]
    return [_hallazgo(
        texto, match.start(1), "REPORTE_NOMBRE_FUERA_DEL_ESTANDAR",
        f"Se identificó que el nombre del procedimiento {nombre} no cumple con la nomenclatura de reportes: "
        f"{'; '.join(problemas)}. Se recomienda nombrarlo con el formato PA_GDD_Tabla_Acción_Finalidad "
        f"(ej.: {sugerido}), ya que así se identifica el área de Gestión de Datos, la tabla y qué hace el "
        f"procedimiento.",
    )]



def _validar_prefijo_parametros(texto: str, limpio: str) -> List[Hallazgo]:
    """Solo CREATE: cada parámetro empieza con la letra de su tipo (c, n, d, b), como las columnas."""
    casos = parametros_sin_prefijo(limpio)
    if not casos:
        return []
    hallazgo = _hallazgo(texto, casos[0][3], "PARAMETRO_SIN_PREFIJO_TIPO", mensaje_parametros_sin_prefijo(casos))
    hallazgo.lineas = sorted({_linea(texto, posicion) for *_, posicion in casos})
    return [hallazgo]


def _validar_prefijo_variables(texto: str, limpio: str) -> List[Hallazgo]:
    """Solo CREATE: cada variable empieza con la letra de su tipo (c, n, d, b, x), igual que los parámetros."""
    casos = variables_sin_prefijo(limpio)
    if not casos:
        return []
    hallazgo = _hallazgo(texto, casos[0][3], "VARIABLE_SIN_PREFIJO_TIPO", mensaje_variables_sin_prefijo(casos))
    hallazgo.lineas = sorted({_linea(texto, posicion) for *_, posicion in casos})
    return [hallazgo]


def _validar_esquema_procedimiento(texto: str, limpio: str) -> List[Hallazgo]:
    """El procedimiento del reporte indica su esquema, tanto al crearlo como al modificarlo."""
    match = re.search(
        rf"\b(CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})",
        limpio, re.IGNORECASE,
    )
    if not match or "." in match.group(2):
        return []
    nombre = match.group(2).strip("[]")
    return [_hallazgo(
        texto, match.start(2), "PROCEDIMIENTO_SIN_ESQUEMA",
        # «Qué hacer»: texto de la usuaria (7 nov.), igual en Negocio.
        f"Se identificó que el procedimiento {nombre} no tiene declarado un esquema. Se recomienda indicar el esquema correspondiente; de ser dbo, colocarlo "
        f"explícitamente (ej.: dbo.{nombre}), ya que, si se omite, se utiliza el esquema predeterminado del "
        f"usuario, lo que podría ocasionar que el objeto se cree o modifique en un esquema distinto al esperado.",
    )]


def _validar_numero_con_texto(texto: str, limpio: str) -> List[Hallazgo]:
    """Columna numérica comparada con un texto ('3001'): una observación con todas (usuaria, 8 nov.).

    Medio si alguna es de una temporal del script (tipo confirmado); bajo si todas son por el prefijo n, con la
    consulta para validar el tipo real.
    """
    observado = numero_comparado_con_texto(texto, limpio, lambda posicion: _linea(texto, posicion))
    if not observado:
        return []
    posicion, mensaje, lineas, certeza, consulta, filas = observado
    hallazgo = _hallazgo(texto, posicion, "COLUMNA_NUMERICA_CON_TEXTO", mensaje)
    if filas:
        hallazgo.grupos = filas  # desde 4 comparaciones, tabla Columna | Tipo | Se compara con (usuaria, 7 dic.)
    if certeza:
        hallazgo.severidad = Severidad.MEDIO
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    if consulta:
        hallazgo.consulta = consulta  # «Copiar consulta de validación»
    return [hallazgo]


def _validar_dependencia_bi(texto: str, limpio: str) -> List[Hallazgo]:
    """Consultas, funciones o procedimientos de la base BI (no productiva): una observación con todos."""
    observado = dependencia_bi(texto, limpio, lambda posicion: _linea(texto, posicion))
    if not observado:
        return []
    posicion, mensaje, lineas = observado
    hallazgo = _hallazgo(texto, posicion, "DEPENDENCIA_BASE_BI", mensaje)
    hallazgo.lineas = lineas
    return [hallazgo]


def _validar_create_or_alter(texto: str, limpio: str) -> List[Hallazgo]:
    """CREATE OR ALTER PROCEDURE: se usa CREATE si es nuevo o ALTER si ya existe (usuaria, 8 nov.)."""
    observado = create_or_alter(limpio)
    return [_hallazgo(texto, observado[0], "CREATE_OR_ALTER", observado[1])] if observado else []


def _validar_encabezado(texto: str, limpio: str) -> List[Hallazgo]:
    """Encabezado de documentación: falta o le faltan datos (una sola regla; usuaria, 8 nov.)."""
    observado = encabezado_observado(texto, limpio)
    if not observado:
        return []
    posicion, mensaje = observado
    return [_hallazgo(texto, posicion, "ENCABEZADO_PROCEDIMIENTO", mensaje)]


def _validar_nombre_del_encabezado(texto: str, limpio: str) -> List[Hallazgo]:
    """El nombre que indica el encabezado es el del procedimiento que se crea (usuaria, 19 nov.)."""
    distinto = nombre_del_encabezado_distinto(texto, limpio)
    if not distinto:
        return []
    posicion, del_encabezado, del_objeto = distinto
    return [_hallazgo(texto, posicion, "NOMBRE_ENCABEZADO_DISTINTO",
                      mensaje_nombre_encabezado_distinto(del_encabezado, del_objeto))]


def _validar_esquema_entre_bases(texto: str, limpio: str) -> List[Hallazgo]:
    """Base..Tabla omite el esquema: mismo texto en Reportes y Negocio (usuaria, 7 nov.)."""
    return [
        _con_elemento(_hallazgo(texto, posicion, "ESQUEMA_OMITIDO_ENTRE_BASES", mensaje), referencia)
        for posicion, mensaje, referencia in esquemas_omitidos(limpio)
    ]


def _validar_order_by_numerico(texto: str, limpio: str) -> List[Hallazgo]:
    """ORDER BY 1, 2: se ordena por posición de columna en vez de por su nombre."""
    hallazgos = []
    for inicio, posiciones in order_by_por_posicion(limpio):
        hallazgos.append(_hallazgo(
            texto, inicio, "ORDER_BY_NUMERICO_PROHIBIDO",
            f"Se identificó un ordenamiento por posición de columna (ORDER BY {', '.join(posiciones)}). "
            f"Se recomienda escribir el nombre de las columnas, ya que si cambia el SELECT el orden "
            f"cambiaría sin notarlo (ej.: ORDER BY cNombre).",
        ))
    return hallazgos


# Cláusulas que abren una parte de la consulta; la última antes de COLLATE
# indica si está en una condición (WHERE, ON, HAVING) o en otra parte.
_CLAUSULAS = re.compile(
    r"\b(WHERE|ON|HAVING|SELECT|FROM|JOIN|GROUP|ORDER|SET|VALUES|TABLE|DECLARE|RETURNS)\b",
    re.IGNORECASE,
)


def _validar_collate_database_default(texto: str, limpio: str) -> List[Hallazgo]:
    """COLLATE DATABASE_DEFAULT depende de cada base: se usa el de la empresa (SQL_Latin1_General_CP1_CI_AS)."""
    hallazgos = []
    for match in re.finditer(r"\bCOLLATE\s+DATABASE_DEFAULT\b", limpio, re.IGNORECASE):
        if dentro_de_openjson(limpio, match.start()):
            continue  # lo observa «COLLATE innecesario en OPENJSON»
        # Texto de la usuaria (8 nov.), el mismo que en Negocio.
        hallazgos.append(_con_elemento(
            _hallazgo(texto, match.start(), "COLLATE_DATABASE_DEFAULT", MENSAJE_COLLATE_DATABASE_DEFAULT),
            "COLLATE DATABASE_DEFAULT"))
    return hallazgos


# Lo que separa una columna de la anterior: coma, paréntesis, comparación o palabra de la consulta.
_ANTES_DE_LA_COLUMNA = re.compile(
    r"[,(=<>]|\b(?:ON|WHERE|AND|OR|SELECT|BY|WHEN|THEN|ELSE|HAVING|SET)\b", re.IGNORECASE
)


def _columna_antes_de(limpio: str, posicion: int) -> Optional[str]:
    """La columna a la que se aplica el COLLATE: «cCod» en «cCod VARCHAR(10) NOT NULL COLLATE …», «a.c» en «a.c COLLATE …»."""
    previo = sin_parentesis_cerrados(limpio[:posicion])
    cortes = list(_ANTES_DE_LA_COLUMNA.finditer(previo))
    inicio = cortes[-1].end() if cortes else 0
    nombre = re.compile(r"\s*([\w.\[\]@#]+)").match(previo, inicio)
    if not nombre or re.match(r"\s*\(", limpio[nombre.end():]):
        return None  # sin nombre, o es una función (LTRIM(a.c) COLLATE …)
    return nombre.group(1)


def _validar_collate_en_condiciones(texto: str, limpio: str) -> List[Hallazgo]:
    """COLLATE no se permite en las condiciones del WHERE ni del JOIN."""
    hallazgos = []
    for match in re.finditer(r"\bCOLLATE\s+\w+", limpio, re.IGNORECASE):
        # Una subconsulta ya cerrada antes del COLLATE (WHERE a IN (SELECT … FROM …) AND c COLLATE …)
        # no cambia la cláusula en la que está.
        previo = sin_parentesis_cerrados(limpio[:match.start()])
        clausulas = _CLAUSULAS.findall(previo[previo.rfind(";") + 1:])
        ultima = clausulas[-1].upper() if clausulas else ""
        if ultima not in {"WHERE", "ON", "HAVING"}:
            continue
        donde = "del JOIN" if ultima == "ON" else f"del {ultima}"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "COLLATE_EN_PREDICADO",
            f"Se identificó un COLLATE en la condición {donde}. Se recomienda definir el COLLATE al crear la "
            f"tabla y no en la condición, ya que en el WHERE o en el JOIN impide usar los índices y vuelve "
            f"lenta la consulta.",
        ), donde))
    return hallazgos


def _validar_left_como_like(texto: str, con_textos: str) -> List[Hallazgo]:
    """LEFT(col, n) = 'abc' en un filtro: con LIKE 'abc%' se aprovechan los índices (ver left_like)."""
    return [
        _con_elemento(_hallazgo(texto, posicion, "LEFT_REEMPLAZABLE_POR_LIKE", mensaje), condicion_de_left(mensaje))
        for posicion, mensaje in left_reemplazable_por_like(con_textos)
    ]


def _validar_funciones_reemplazables(texto: str, limpio: str) -> List[Hallazgo]:
    """Funciones con una alternativa nativa mejor: TRIM, STRING_AGG y STRING_SPLIT."""
    hallazgos = []
    for match in re.finditer(r"\b(?:LTRIM\s*\(\s*RTRIM|RTRIM\s*\(\s*LTRIM)\s*\(", limpio, re.IGNORECASE):
        hallazgos.append(_hallazgo(
            texto, match.start(), "LTRIM_RTRIM_PROHIBIDO",
            "Se identificó el uso de LTRIM(RTRIM(...)) para eliminar espacios al inicio y al final de una cadena. "
            "Se recomienda reemplazarlo por TRIM, que realiza la misma operación con una sola función "
            "(ej.: TRIM(cNombre)).",
        ))
    for match in re.finditer(r"\bFOR\s+XML\s+PATH\s*\(\s*(?:''|\"\")\s*\)", limpio, re.IGNORECASE):
        con_stuff = re.search(r"\bSTUFF\s*\(", _sentencia(limpio, match.start()), re.IGNORECASE)
        forma = "FOR XML PATH y STUFF" if con_stuff else "FOR XML PATH"
        inicio = limpio.rfind(";", 0, match.start()) + 1
        stuff_previos = list(re.finditer(r"\bSTUFF\s*\(", limpio[inicio:match.start()], re.IGNORECASE))
        posicion = inicio + stuff_previos[-1].start() if stuff_previos else match.start()
        hallazgos.append(_hallazgo(
            texto, posicion, "STUFF_FOR_XML_PATH_PROHIBIDO",
            f"Se identificó una concatenación de valores con {forma}. Se recomienda usar STRING_AGG, ya que "
            f"une los valores con su separador de forma más simple y legible (ej.: STRING_AGG(cNombre, ',')).",
        ))
    for match in re.finditer(r"(?:\b\w+\s*\.\s*)?\bfn_split\s*\(", limpio, re.IGNORECASE):
        hallazgos.append(_hallazgo(
            texto, match.start(), "FN_SPLIT_PROHIBIDO",
            "Se identificó el uso de la función fn_Split para dividir un texto. Se recomienda usar "
            "STRING_SPLIT, ya que es nativa de SQL Server y mejora el rendimiento "
            "(ej.: SELECT value FROM STRING_SPLIT('Juan,Pedro', ',')).",
        ))
    return hallazgos


def _validar_create_de_procedimiento_existente(texto: str, limpio: str) -> List[Hallazgo]:
    """CREATE de un reporte cuyo encabezado ya registra cambios: podría ser un ALTER (usuaria, 9 dic., PRB09; mismo
    texto que en Procedimientos: «son cosas puntuales»)."""
    observado = create_de_un_procedimiento_existente(texto, limpio)
    if not observado:
        return []
    posicion, mensaje = observado
    return [_hallazgo(texto, posicion, "CREATE_EN_PROCEDIMIENTO_EXISTENTE", mensaje)]


def _validar_alter_de_procedimiento_nuevo(texto: str, limpio: str) -> List[Hallazgo]:
    """ALTER en un reporte recién creado y sin cambios en su historial: podría ser un CREATE (usuaria, 1 dic.)."""
    observado = alter_de_un_procedimiento_nuevo(texto, limpio)
    if not observado:
        return []
    posicion, mensaje = observado
    return [_hallazgo(texto, posicion, "ALTER_EN_PROCEDIMIENTO_NUEVO", mensaje)]


def _validar_variables_de_tabla(texto: str, limpio: str) -> List[Hallazgo]:
    """Variables de tabla declaradas que no se leen en ninguna parte (usuaria, 8 nov.). Las que solo se declaran y las
    que se llenan pero no se leen van en observaciones separadas, cada una con su texto (13 nov.)."""
    descartes = tablas_para_descartar(limpio)
    casos = [c for c in variables_de_tabla_sin_uso(limpio) if c[0].lower() not in descartes]
    if not casos:
        return []
    llenadas = set(variables_de_tabla_llenadas(limpio, [variable for variable, _ in casos]))
    hallazgos = []
    for grupo, regla, redactar in (
        ([c for c in casos if c[0] not in llenadas], "VARIABLE_TABLA_SIN_USO", mensaje_variables_de_tabla_sin_uso),
        ([c for c in casos if c[0] in llenadas], "VARIABLE_TABLA_LLENADA_SIN_USO", mensaje_variables_de_tabla_llenadas),
    ):
        if not grupo:
            continue
        hallazgo = _hallazgo(texto, grupo[0][1], regla, redactar([variable for variable, _ in grupo]))
        if len(grupo) > 1:
            hallazgo.lineas = sorted({_linea(texto, posicion) for _, posicion in grupo})
        hallazgos.append(hallazgo)
    return hallazgos


def _validar_variables(texto: str, limpio: str) -> List[Hallazgo]:
    """Variables que se declaran y nunca más aparecen (una asignación como SET @x = … ya cuenta como uso).

    Todas van en una sola observación: en plural si son varias, con sus líneas para recorrerlas.
    """
    casos = variables_sin_uso(limpio)
    if not casos:
        return []
    mensaje = mensaje_variables_sin_uso([variable for variable, _ in casos])
    hallazgo = _hallazgo(texto, casos[0][1], "VARIABLE_DECLARADA_SIN_USO", mensaje)
    if len(casos) > 1:
        hallazgo.lineas = sorted({_linea(texto, posicion) for _, posicion in casos})
    return [hallazgo]


# Reglas que, repetidas, se resumen por elemento (tabla, función): «dbo.Cliente (líneas 9, 12)».
_PLANTILLAS_AGRUPADAS = {
    "SELECT_ESTRELLA_PROHIBIDO": (
        "usos de SELECT *",
        "Se recomienda especificar únicamente las columnas requeridas para evitar la lectura de datos "
        "innecesarios y mejorar el rendimiento de la consulta.",
    ),
    "SELECT_INTO_PROHIBIDO": (
        "tablas creadas con SELECT INTO",
        "Se recomienda definir su estructura mediante CREATE TABLE e insertar los datos posteriormente con "
        "INSERT INTO.",
    ),
}


def _mensaje_sin_nolock(tablas: List[str]) -> str:
    """Texto de la usuaria; con varias tablas, una sola frase: «las tablas dbo.Cliente y dbo.Agencia»."""
    if len(tablas) == 1:
        return (f"Se identificó que la tabla {tablas[0]} no utiliza WITH (NOLOCK). Se recomienda añadir WITH (NOLOCK) "
                f"para reducir la posibilidad de bloqueos durante la lectura de datos mientras otros procesos "
                f"realizan operaciones sobre la tabla.")
    if len(tablas) >= 3:
        # Desde 3 tablas, la pantalla las muestra como cajitas (opción A de la usuaria, 8 nov.).
        problema = f"Se identificó que las siguientes tablas no utilizan WITH (NOLOCK): {'; '.join(tablas)}."
    else:
        problema = f"Se identificó que las tablas {', '.join(tablas[:-1])} y {tablas[-1]} no utilizan WITH (NOLOCK)."
    return (f"{problema} Se recomienda añadir WITH (NOLOCK) "
            f"para reducir la posibilidad de bloqueos durante la lectura de datos mientras otros procesos "
            f"realizan operaciones sobre las tablas.")


def _agrupar_sin_nolock(grupo: List[Hallazgo]) -> Hallazgo:
    """Todas las tablas sin NOLOCK en una sola observación; las líneas van en el encabezado."""
    ordenados = sorted(grupo, key=lambda h: h.linea)
    # dbo.Cliente, [dbo].[Cliente] y Cliente son la misma tabla: una vez (ver nombre_de_tabla).
    tablas = tablas_unicas(h.elemento for h in ordenados)
    resumen = Hallazgo(
        linea=ordenados[0].linea,
        origen=ordenados[0].origen,
        severidad=ordenados[0].severidad,
        regla="TABLA_FISICA_SIN_NOLOCK",
        mensaje=_mensaje_sin_nolock(tablas),
    )
    resumen.lineas = sorted({h.linea for h in grupo})
    return resumen


def _agrupar_por_elemento(regla: str, grupo: List[Hallazgo]) -> Hallazgo:
    sustantivo, accion = _PLANTILLAS_AGRUPADAS[regla]
    # Cada elemento una vez y sin líneas: van solo arriba de la observación (usuaria, 21 nov.).
    elementos = list(dict.fromkeys(hallazgo.elemento for hallazgo in sorted(grupo, key=lambda h: h.linea)))
    numeros = sorted({hallazgo.linea for hallazgo in grupo})
    if len(elementos) == 1:
        # La misma tabla varias veces (#Tmp creada dos veces): su mensaje una vez, no «2 tablas: #Tmp» (22 nov.).
        unico = sorted(grupo, key=lambda h: h.linea)[0]
        unico.lineas = numeros
        return unico
    resumen = Hallazgo(
        linea=numeros[0],
        origen=grupo[0].origen,
        severidad=grupo[0].severidad,
        regla=regla,
        # Se cuentan las tablas distintas, no las veces (usuaria, 22 nov.).
        mensaje=f"Se identificaron {len(elementos)} {sustantivo}: {'; '.join(elementos)}. {accion}",
    )
    resumen.lineas = numeros  # para recorrer los casos uno a uno desde «Ver en el código»
    return resumen


def _con_elemento(hallazgo: Hallazgo, elemento: str, detalle: Optional[str] = None) -> Hallazgo:
    """Lo que se nombra en la observación (y su detalle) para agruparla sin repetir la frase."""
    hallazgo.elemento, hallazgo.detalle = elemento, detalle
    return hallazgo


def _in_repetido(grupo: List[Hallazgo]) -> str:
    operadores = list(dict.fromkeys(getattr(h, "operador", "IN") for h in grupo))
    return f"Se identificó el uso de {' y '.join(operadores)} para comparar un único valor."


def _in_que_hacer(grupo: List[Hallazgo]) -> str:
    operadores = list(dict.fromkeys(getattr(h, "operador", "IN") for h in grupo))
    if len(operadores) == 1:
        return accion_del_primero(grupo)
    return ("Se recomienda utilizar el operador = en lugar de IN y <> en lugar de NOT IN cuando se compara un solo "
            "valor.")


def _bloqueo_que_hacer(grupo: List[Hallazgo]) -> str:
    accion = ("Se recomienda retirarlas y usar WITH(NOLOCK), ya que un reporte solo consulta datos y bloquear filas "
              "detiene a los procesos que están registrando operaciones.")
    if any(h.elemento == "READPAST" for h in grupo):
        accion += " En el caso de READPAST, además, el reporte podría dejar fuera registros sin avisar."
    return accion


# Varias observaciones de una regla en una sola, sin repetir la frase (usuaria, 21 nov.): 2 casos en el párrafo,
# 3 en viñetas, más de 3 en tabla; lo mismo repetido, una sola frase.
_AGRUPADAS = {
    # Sin repetir la frase en cada caso (usuaria, 22 nov.).
    # 22 nov.: con 2 GOTO aún salía «Se encontraron 2 observaciones de este tipo»; mismo texto que en Procedimientos.
    "GOTO_PROHIBIDO": Plantilla(
        parrafo="Se identificaron instrucciones GOTO hacia las etiquetas {casos}.",
        lista="Se identificaron instrucciones GOTO hacia las siguientes etiquetas",
        que_hacer=accion_del_primero,
        fila="Etiqueta",
    ),
    "COLLATE_EN_PREDICADO": Plantilla(
        parrafo="Se identificaron COLLATE en las condiciones {casos}.",
        lista="Se identificaron COLLATE en las siguientes condiciones",
        que_hacer=accion_del_primero,
        fila="Condición",
    ),
    "STUFF_FOR_XML_PATH_PROHIBIDO": Plantilla(
        repetido="Se identificaron concatenaciones de valores con FOR XML PATH.",
        que_hacer=accion_del_primero,
    ),
    "LEFT_REEMPLAZABLE_POR_LIKE": Plantilla(
        parrafo="Se identificó el uso de {casos} en condiciones.",
        lista="Se identificó el uso de las siguientes condiciones",
        que_hacer=accion_del_primero,
        fila="Condición",
    ),
    "OPENJSON_COLLATE_INNECESARIO": Plantilla(
        parrafo="Se identificó el uso de COLLATE en las columnas {casos} de los bloques OPENJSON.",
        lista="Se identificó el uso de COLLATE en las siguientes columnas de los bloques OPENJSON",
        que_hacer=accion_del_primero,
        fila="Columnas",
    ),
    "NOLOCK_EN_TABLA_TEMPORAL": Plantilla(
        parrafo="Se identificó que las tablas temporales {casos} tienen WITH(NOLOCK).",
        lista="Se identificaron las siguientes tablas temporales con WITH(NOLOCK)",
        que_hacer="Se recomienda retirarlo, ya que las tablas temporales solo existen en la sesión del reporte y no "
                  "generan bloqueos con otros procesos.",
        fila="Tabla temporal",
    ),
    "MODIFICACION_TABLA_FISICA": Plantilla(
        parrafo="Se identificó que el reporte modifica las tablas {casos}.",
        uno="Se identificó que el reporte modifica la tabla {casos}.",
        lista="Se identificó que el reporte modifica las siguientes tablas",
        que_hacer=accion_del_primero,
        fila="Tabla",
        columna="Operación",
    ),
    "HINT_BLOQUEO_PROHIBIDO": Plantilla(
        parrafo="Se identificó el uso de {casos}.",
        lista="Se identificó el uso de las siguientes sugerencias de bloqueo",
        que_hacer=_bloqueo_que_hacer,
        fila="Sugerencia",
        columna="Qué hace",
        columna_en_texto=True,
    ),
    "HINT_PLAN_PROHIBIDO": Plantilla(
        parrafo="Se identificó el uso de {casos}, que le indican al motor de base de datos cómo ejecutar la consulta.",
        lista="Se identificó el uso de las siguientes sugerencias que le indican al motor de base de datos cómo "
              "ejecutar la consulta",
        que_hacer="Se recomienda retirarlas, ya que no está permitido forzar al motor y es el optimizador quien "
                  "decide el mejor plan de ejecución.",
        fila="Sugerencia",
    ),
    "CATALOGO_SISTEMA_PROHIBIDO": Plantilla(
        parrafo="Se identificaron consultas a tablas internas de SQL Server ({casos}).",
        lista="Se identificaron consultas a las siguientes tablas internas de SQL Server",
        que_hacer=accion_del_primero,
        fila="Tabla interna",
    ),
    "ESQUEMA_OMITIDO_ENTRE_BASES": PLANTILLA_ESQUEMA_ENTRE_BASES,
    "VARCHAR_MAX_PROHIBIDO": Plantilla(
        parrafo="Se identificaron declaraciones con tamaño MAX que no guardan JSON, XML ni HTML: {casos}.",
        lista="Se identificaron las siguientes declaraciones con tamaño MAX que no guardan JSON, XML ni HTML",
        detalle_comun=True,
        parrafo_comun="Se identificó que {casos} se declaran como {detalle} y no guardan JSON, XML ni HTML.",
        lista_comun="Se identificaron las siguientes variables declaradas como {detalle} que no guardan JSON, XML "
                    "ni HTML",
        que_hacer="Se recomienda definir un tamaño fijo, ya que el tamaño MAX solo se permite para JSON, XML o HTML "
                  "y consume más memoria (ej.: VARCHAR(500)).",
        fila="Declaración",
        columna="Tipo",
    ),
    "IN_CON_UN_SOLO_VALOR": Plantilla(repetido=_in_repetido, que_hacer=_in_que_hacer),
    "ORDER_BY_NUMERICO_PROHIBIDO": Plantilla(
        repetido="Se identificaron ordenamientos por posición de columna (ORDER BY con números).",
        que_hacer=accion_del_primero,
    ),
    "WHILE_PROHIBIDO": Plantilla(
        repetido="Se identificó el uso de WHILE en un procedimiento nuevo.",
        que_hacer=accion_del_primero,
    ),
    "COLLATE_DATABASE_DEFAULT": PLANTILLA_COLLATE_DATABASE_DEFAULT,
}


def _agrupar_hallazgos_repetidos(hallazgos: List[Hallazgo]) -> List[Hallazgo]:
    """Resume observaciones repetidas de cualquier regla."""
    grupos: Dict[str, List[Hallazgo]] = {}
    orden: List[str] = []
    for hallazgo in hallazgos:
        if hallazgo.regla not in grupos:
            grupos[hallazgo.regla] = []
            orden.append(hallazgo.regla)
        grupos[hallazgo.regla].append(hallazgo)

    resumidos: List[Hallazgo] = []
    for regla in orden:
        grupo = grupos[regla]
        if len(grupo) == 1:
            resumidos.append(grupo[0])
            continue
        if regla == "TABLA_FISICA_SIN_NOLOCK":
            resumidos.append(_agrupar_sin_nolock(grupo))
            continue
        if regla in _PLANTILLAS_AGRUPADAS and all(getattr(h, "elemento", None) for h in grupo):
            resumidos.append(_agrupar_por_elemento(regla, grupo))
            continue
        if regla in _AGRUPADAS:
            resumidos.append(agrupar_casos(grupo, _AGRUPADAS[regla]))
            continue

        numeros = sorted({hallazgo.linea for hallazgo in grupo})
        if len({h.mensaje for h in grupo}) == 1:
            # Lo mismo en varias líneas: su mensaje una vez; las líneas van arriba de la observación (usuaria,
            # 22 nov.: sin «Se encontraron 2 observaciones de este tipo»).
            unico = grupo[0]
            unico.linea, unico.lineas = numeros[0], numeros
            resumidos.append(unico)
            continue
        # Las líneas van solo arriba de la observación, no en el texto (usuaria, 21 nov.).
        # Cada mensaje es "qué pasa. Qué hacer.": se listan los hechos y la acción
        # se dice una sola vez (la del primero; solo cambia el ejemplo).
        partes = [re.split(r"(?<=\.)\s+|, por lo que (?=se recomienda)", h.mensaje, maxsplit=1) for h in grupo]
        partes = [[p[0], p[1][:1].upper() + p[1][1:]] if len(p) == 2 else p for p in partes]
        if all(len(p) == 2 for p in partes):
            hechos = list(dict.fromkeys(p[0][:1].lower() + p[0][1:].rstrip(".") for p in partes))
            detalles = ["; ".join(hechos) + ".", partes[0][1]]
        else:
            detalles = list(dict.fromkeys(h.mensaje for h in grupo))
        resumen = Hallazgo(
            linea=grupo[0].linea,
            origen=grupo[0].origen,
            severidad=grupo[0].severidad,
            regla=regla,
            mensaje=(
                f"Se encontraron {len(grupo)} observaciones de este tipo: "
                f"{' '.join(detalles)}"
            ),
        )
        resumen.lineas = numeros  # para recorrer los casos uno a uno desde «Ver en el código»
        resumidos.append(resumen)
    return resumidos


def _validar_caracteres_danados(texto: str) -> List[Hallazgo]:
    """Textos con caracteres dañados (�, DepÃ³sito) que se grabarán así en la base (usuaria, 8 nov.)."""
    observado = caracteres_danados(texto, lambda posicion: _linea(texto, posicion))
    if not observado:
        return []
    posicion, mensaje, lineas = observado
    hallazgo = _hallazgo(texto, posicion, "CARACTERES_DANADOS", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return [hallazgo]


def _validar_temporal_sin_uso(texto: str, limpio: str) -> List[Hallazgo]:
    """Temporal que se crea y se llena, pero no se lee en ninguna parte (usuaria, 8 nov.)."""
    agrupado = temporal_sin_uso_agrupado(texto, limpio, lambda posicion: _linea(texto, posicion))
    if not agrupado:
        return []
    posicion, mensaje, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "TEMPORAL_SIN_USO", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return [hallazgo]


def _validar_temporales_sin_crear(texto: str, limpio: str) -> List[Hallazgo]:
    """Tabla temporal que se usa pero nunca se crea: el procedimiento falla al ejecutarse (crítico). Si su
    creación está documentada en el encabezado, es «Tabla temporal externa» (bajo; usuaria, 13 nov.)."""
    hallazgos = []
    for regla, resultado in (
        ("TEMPORAL_SIN_CREAR", temporales_sin_crear(limpio, lambda posicion: _linea(texto, posicion), texto)),
        ("TEMPORAL_EXTERNA", temporales_externas(texto, limpio, lambda posicion: _linea(texto, posicion))),
        ("TEMPORAL_SIN_CREAR_VALIDAR",
         temporales_por_validar(limpio, lambda posicion: _linea(texto, posicion), texto)),
    ):
        if not resultado:
            continue
        posicion, mensaje, grupos, lineas = resultado
        hallazgo = _hallazgo(texto, posicion, regla, mensaje)
        hallazgo.grupos, hallazgo.lineas = grupos, lineas
        if regla == "TEMPORAL_EXTERNA":
            # Lo encontrado ocupa dos oraciones (texto de la usuaria): el «Qué hacer» empieza en «Se recomienda».
            hallazgo.inicio_que_hacer = mensaje.index("Se recomienda")
        hallazgos.append(hallazgo)
    return hallazgos


def verificar_reporte(texto_sql: str) -> List[Hallazgo]:
    """Aplica las reglas específicas de procedimientos almacenados de reportes."""
    limpio = _quitar_comentarios(texto_sql)
    hallazgos: List[Hallazgo] = []
    hallazgos.extend(_validar_nolock(texto_sql, limpio))
    sin_comentarios = _quitar_comentarios(texto_sql, vaciar_textos=False)
    hallazgos.extend(_validar_hints(texto_sql, sin_comentarios))
    hallazgos.extend(_validar_indice_forzado(texto_sql, limpio))
    hallazgos.extend(_validar_encabezado(texto_sql, limpio))
    hallazgos.extend(_validar_alter_de_procedimiento_nuevo(texto_sql, limpio))
    hallazgos.extend(_validar_create_de_procedimiento_existente(texto_sql, limpio))
    hallazgos.extend(_validar_nombre_del_encabezado(texto_sql, limpio))
    hallazgos.extend(_validar_create_or_alter(texto_sql, limpio))
    hallazgos.extend(_validar_dependencia_bi(texto_sql, limpio))
    hallazgos.extend(_validar_numero_con_texto(texto_sql, limpio))
    hallazgos.extend(_validar_hints_bloqueo(texto_sql, sin_comentarios))
    hallazgos.extend(_validar_comentarios_codigo(texto_sql))
    hallazgos.extend(_validar_select_estrella_en_exists(texto_sql, limpio))
    hallazgos.extend(_validar_tablas_temporales(texto_sql, limpio))
    hallazgos.extend(_validar_temporales_sin_crear(texto_sql, limpio))
    hallazgos.extend(_validar_temporal_sin_uso(texto_sql, limpio))
    hallazgos.extend(_validar_caracteres_danados(texto_sql))
    hallazgos.extend(_validar_sentencias(texto_sql, limpio))
    # «…, * FROM #T»: el * después de una coma también es SELECT * (usuaria, 8 nov.).
    for posicion, tabla in estrellas_tras_coma(limpio):
        if tabla and re.match(_CATALOGOS_PROHIBIDOS, tabla, re.IGNORECASE):
            continue  # ya lo marca «Catálogo de sistema prohibido»
        hallazgos.append(marcar_select_estrella(_hallazgo(
            texto_sql, posicion, "SELECT_ESTRELLA_PROHIBIDO", "Se identificó el uso de SELECT *."), tabla))
    hallazgos.extend(_validar_sintaxis_prohibida(texto_sql, limpio))
    hallazgos.extend(_validar_varchar_max(texto_sql, limpio))
    hallazgos.extend(_validar_drop_table_if_exists(texto_sql))
    hallazgos.extend(_validar_eliminacion_temporal_con_procedimiento(texto_sql))
    hallazgos.extend(_validar_collate_openjson(texto_sql, limpio))
    hallazgos.extend(_validar_control_de_flujo(texto_sql, limpio))
    hallazgos.extend(_validar_transacciones(texto_sql, limpio))
    hallazgos.extend(_validar_esquema_procedimiento(texto_sql, limpio))
    hallazgos.extend(_validar_accion_del_nombre(texto_sql, limpio))
    hallazgos.extend(_validar_prefijo_parametros(texto_sql, limpio))
    hallazgos.extend(_validar_prefijo_variables(texto_sql, limpio))
    hallazgos.extend(_validar_esquema_entre_bases(texto_sql, limpio))
    hallazgos.extend(_validar_order_by_numerico(texto_sql, limpio))
    hallazgos.extend(_validar_collate_en_condiciones(texto_sql, limpio))
    hallazgos.extend(_validar_collate_database_default(texto_sql, limpio))
    hallazgos.extend(_validar_funciones_reemplazables(texto_sql, limpio))
    hallazgos.extend(_validar_left_como_like(texto_sql, sin_comentarios))
    hallazgos.extend(_validar_modificaciones_fisicas(texto_sql, limpio))
    hallazgos.extend(_validar_variables(texto_sql, limpio))
    hallazgos.extend(_validar_variables_de_tabla(texto_sql, limpio))
    # LEFT(col, 1) IN ('A') ya se observa como LIKE (que reemplaza también al IN): no se repite.
    lineas_like = {h.linea for h in hallazgos if h.regla == "LEFT_REEMPLAZABLE_POR_LIKE"}
    hallazgos = [
        h for h in hallazgos
        if not (h.regla == "IN_CON_UN_SOLO_VALOR" and h.linea in lineas_like
                and re.search(r"\(ej\.: WHERE (?:LEFT|SUBSTRING)\s*\(", h.mensaje, re.IGNORECASE))
    ]
    # Las reglas desactivadas en el catálogo no se reportan.
    hallazgos = [h for h in hallazgos if REGLAS_REPORTES[h.regla].activo]
    # Todos los SELECT * en una sola observación con el texto de la usuaria (7 nov.).
    return _agrupar_hallazgos_repetidos(unir_select_estrella(hallazgos))