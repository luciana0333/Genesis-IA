# -*- coding: utf-8 -*-
"""Reglas para procedimientos almacenados normales, fuera de reportes."""

import re
from typing import Dict, List, Optional, Set, Tuple

from app.analizadores.varchar_max_html import (arma_html, convierte_xml_json_html, nombre_de_html, prefijo_json,
                                               sentencia_de as _sentencia_varchar)
from app.analizadores.collate_temporales import MENSAJE_COLLATE_DATABASE_DEFAULT, collate_agrupado
from app.analizadores.caracteres_danados import caracteres_danados
from app.analizadores.variables_sin_uso import (
    mensaje_variables_de_tabla_llenadas, mensaje_variables_de_tabla_sin_uso,
    variables_de_tabla_llenadas, variables_de_tabla_sin_uso,
)
# Casos válidos compartidos con Reportes (una sola copia; usuaria, 1 dic.).
from app.analizadores.excepciones_compartidas import (
    en_tabla_para_descartar,
    raiserror_informativo as _raiserror_informativo, tablas_para_descartar as _tablas_para_descartar,
    va_a_columna_json as _va_a_columna_json,
)
from app.analizadores.temporal_sin_uso import temporal_sin_uso_agrupado
from app.analizadores.temporales_sin_crear import (
    temporales_externas, temporales_por_validar, temporales_sin_crear,
)
from app.analizadores.comentarios_codigo import codigo_comentado_agrupado
from app.analizadores.comentarios_prueba import es_bloque_de_prueba, nombre_del_procedimiento
from app.analizadores.create_or_alter import create_or_alter
from app.analizadores.dependencia_bi import dependencia_bi
from app.analizadores.numero_comparado_con_texto import numero_comparado_con_texto
from app.analizadores.encabezado import (
    alter_de_un_procedimiento_nuevo, create_de_un_procedimiento_existente, encabezado_observado, mensaje_nombre_encabezado_distinto,
    nombre_del_encabezado_distinto,
)
from app.analizadores.esquema_entre_bases import esquemas_omitidos
from app.analizadores.agrupar_casos import Plantilla, accion_del_primero, agrupar_casos
from app.analizadores.plantillas_agrupadas import PLANTILLA_COLLATE_DATABASE_DEFAULT, PLANTILLA_ESQUEMA_ENTRE_BASES
from app.analizadores.indice_forzado import indice_forzado_agrupado
from app.analizadores.openxml import openxml_agrupado
from app.analizadores.select_estrella import (
    REGLA_EXISTS as REGLA_SELECT_EN_EXISTS, en_exists, mensaje_select_estrella_en_exists, select_estrella_en_exists,
    estrellas_tras_coma, marcar as marcar_select_estrella, unir_select_estrella,
)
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
from app.analizadores.punto_y_coma import REGLA as REGLA_PUNTO_Y_COMA, punto_y_coma_repetido
from app.analizadores.parametros_prefijo import (
    mensaje_parametros_sin_prefijo, mensaje_variables_sin_prefijo, parametros_sin_prefijo, variables_sin_prefijo,
)
from app.analizadores.sql_parentesis import expresion_antes, sin_parentesis_cerrados
from app.analizadores.variables_sin_uso import mensaje_variables_sin_uso, variables_sin_uso
from app.modelos.hallazgo import Hallazgo, OrigenAnalisis, Severidad
from app.reglas.reglas_procedimientos_normales import REGLAS_PROCEDIMIENTOS_NORMALES
from app.analizadores.analizador_tablas import _PASCAL_CASE, _a_pascal_case, _revisar_siglas, _texto_siglas


_IDENTIFICADOR = r"(?:\[[^\]]+\]|[#@]?[A-Za-z_][\w$#]*)"
# Palabras completas (\b): «RECOMPILE» o «FAST» dentro de un nombre (cRecompileFlag, nFastId) no son hints.
_HINTS_PROHIBIDOS = (
    r"\bOPTION\s*\([^)]*\)|\bFORCESEEK\b|\bFORCESCAN\b|\bRECOMPILE\b|\bNOEXPAND\b|"
    r"\b(?:LOOP|HASH|MERGE|REMOTE)\s+JOIN\b|\bOPTIMIZE\s+FOR\b|\bMAXDOP\s*\(|\bFAST\s+\d+\b|"
    r"\bSET\s+FORCEPLAN\s+ON\b"
)
# Hints de bloqueo: fuerzan al motor a bloquear de una forma determinada.
# Cada uno con lo que hace, para explicarlo en el mensaje.
_HINTS_BLOQUEO = {
    "UPDLOCK": "bloquea las filas leídas como si se fueran a actualizar y las mantiene bloqueadas hasta que "
               "termina la transacción",
    "HOLDLOCK": "mantiene bloqueadas las filas leídas hasta que termina la transacción, como el aislamiento "
                "SERIALIZABLE",
    "SERIALIZABLE": "mantiene bloqueadas las filas leídas hasta que termina la transacción",
    "REPEATABLEREAD": "mantiene bloqueadas las filas leídas hasta que termina la transacción",
    "XLOCK": "toma un bloqueo exclusivo sobre las filas leídas",
    "TABLOCKX": "toma un bloqueo exclusivo sobre toda la tabla",
    "TABLOCK": "bloquea toda la tabla en lugar de solo las filas usadas",
    "PAGLOCK": "obliga al motor a bloquear páginas completas",
    "ROWLOCK": "obliga al motor a bloquear fila por fila",
    "READPAST": "salta las filas que otro proceso tiene bloqueadas",
    **HINTS_BLOQUEO_NUEVOS,
}
# Palabras que pueden ir antes de un hint de bloqueo dentro del mismo paréntesis.
_HINTS_DE_TABLA = set(_HINTS_BLOQUEO) | {
    "NOLOCK", "READUNCOMMITTED", "READCOMMITTED", "FORCESEEK", "FORCESCAN", "NOEXPAND", "NOWAIT",
}
_PALABRAS_SQL_COMENTADAS = r"SELECT|INSERT|UPDATE|DELETE|MERGE|EXEC(?:UTE)?|DECLARE|CREATE|ALTER|DROP|WHILE|GOTO"
_TIPOS_TEXTO = r"(?:N?VARCHAR|N?CHAR|TEXT|NTEXT)\b"
_CATALOGO_SISTEMA = r"\bsys\s*\.\s*[A-Za-z_][\w$]*"
_SQL_DINAMICO = r"\b(?:sp_executesql\b|EXEC(?:UTE)?\s*(?:\(\s*)?(?:N?['\"]|@))"


def _linea(texto: str, posicion: int) -> int:
    return texto.count("\n", 0, posicion) + 1


def _hallazgo(texto: str, posicion: int, regla: str, mensaje: str) -> Hallazgo:
    """Hallazgo con la severidad definida en el catálogo de procedimientos."""
    return Hallazgo(
        linea=_linea(texto, posicion),
        origen=OrigenAnalisis.REGLAS_ESTATICAS,
        severidad=Severidad(REGLAS_PROCEDIMIENTOS_NORMALES[regla].severidad),
        regla=regla,
        mensaje=mensaje,
    )


# Un texto es SQL dinámico si se asigna a una variable, se concatena o se pasa
# a EXEC / sp_executesql, y además contiene una consulta: ese sí se revisa.
# El «=» cuenta solo si se asigna a una VARIABLE (SET @cSql = '…', DECLARE @cSql NVARCHAR(MAX) = '…'): en
# «UPDATE … SET cObs = 'FROM Tabla'» el texto va a una columna y no es una consulta (revisión de scripts, 29 nov.).
_ANTES_DE_SQL_DINAMICO = re.compile(
    r"(?:@[\w$#@]+\s*(?:[A-Za-z_]\w*\s*(?:\(\s*(?:\d+|MAX)\s*(?:,\s*\d+\s*)?\))?\s*)?=|\+|\bEXEC(?:UTE)?\s*\(?"
    r"|\bsp_executesql)\s*N?$", re.IGNORECASE)
_CONTENIDO_SQL = re.compile(r"\b(?:SELECT|FROM|JOIN|INSERT|UPDATE|DELETE|MERGE)\b", re.IGNORECASE)


def _quitar_comentarios(texto: str) -> str:
    """
    Reemplaza por espacios los comentarios y el contenido de los textos ('...'),
    conservando las comillas, los saltos de línea y las posiciones. Así un
    mensaje como 'SELECT * FROM sys.objects' no se revisa como código. El SQL
    dinámico (N'SELECT ...' asignado o ejecutado) sí se conserva: es código.
    Se recorre una sola vez para que un '--' dentro de un texto no se tome
    como comentario. (El código comentado se revisa aparte, sobre el original.)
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
            contenido = texto[i + 1:j]
            es_sql = (_ANTES_DE_SQL_DINAMICO.search(texto[max(0, i - 40):i])
                      and _CONTENIDO_SQL.search(contenido))
            if not es_sql:
                salida[i + 1:j] = [c if c == "\n" else " " for c in contenido]
            i = j + 1
        else:
            i += 1
    return "".join(salida)


def _quitar_solo_comentarios(texto: str) -> str:
    """Quita los comentarios pero conserva el contenido de los textos."""
    texto = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), texto, flags=re.DOTALL)
    return re.sub(r"--[^\r\n]*", lambda m: " " * len(m.group(0)), texto)


def _es_temporal(nombre: str) -> bool:
    """Tabla temporal (#T) o variable de tabla (@T)."""
    return nombre.strip("[]").startswith(("#", "@"))


_REFERENCIA = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"


def _limpiar_nombre(nombre: str) -> str:
    return re.sub(r"\s*\.\s*", ".", nombre.strip())


def _tabla_del_from(limpio: str, posicion: int) -> str:
    """Primera tabla del FROM de la sentencia que empieza en `posicion`."""
    fin = limpio.find(";", posicion)
    tramo = limpio[posicion:fin if fin >= 0 else len(limpio)]
    # Admite Base..Tabla (esquema omitido) para nombrar la tabla completa.
    encontrado = re.search(
        rf"\bFROM\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})", tramo, re.IGNORECASE,
    )
    return _limpiar_nombre(encontrado.group(1)) if encontrado else ""


def _nombre_declarado_antes(limpio: str, posicion: int) -> str:
    """Variable o columna declarada justo antes de un tipo (ej.: @doc VARBINARY)."""
    encontrado = re.search(r"(@?[A-Za-z_]\w*)\s+$", limpio[:posicion])
    if encontrado and encontrado.group(1).upper() not in {"AS", "CAST", "CONVERT", "DECLARE", "TABLE"}:
        return encontrado.group(1)
    return ""


def _validar_control_flujo(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for match in re.finditer(r"\bWHILE\b", limpio, re.IGNORECASE):
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "WHILE_PROHIBIDO",
            "Se identificó el uso de un bucle WHILE en el procedimiento. Se recomienda evaluar otras alternativas "
            "que permitan procesar los registros en conjunto y evitar el uso de WHILE, ya que puede generar "
            "bucles infinitos y afectar el rendimiento del procedimiento.",
        ), "WHILE"))
    for match in re.finditer(r"\bGOTO\b\s*(\w*)", limpio, re.IGNORECASE):
        etiqueta = f" hacia la etiqueta {match.group(1)}" if match.group(1) else ""
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "GOTO_PROHIBIDO",
            # «Qué hacer»: texto de la usuaria (1 nov.).
            f"Se identificó una instrucción GOTO{etiqueta}. Se recomienda evitar el uso de GOTO, ya que altera "
            f"el flujo de ejecución y dificulta la lectura, el mantenimiento y la depuración del procedimiento. "
            f"Se sugiere evaluar alternativas de control de flujo.",
        ), match.group(1) or None))
    # «OPTION (MERGE JOIN)» / «MERGE UNION» son sugerencias del plan, no una sentencia MERGE (22 nov.).
    for match in re.finditer(rf"\bMERGE\b(?!\s+(?:JOIN|UNION)\b)(?:\s+(?:TOP\s*\([^)]*\)\s*)?(?:INTO\s+)?({_REFERENCIA}))?",
                             limpio, re.IGNORECASE):
        tabla = f" sobre la tabla {_limpiar_nombre(match.group(1))}" if match.group(1) else ""
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "MERGE_PROHIBIDO",
            f"Se detectó una sentencia MERGE{tabla}. Se recomienda validar si su uso está justificado y, "
            f"de ser posible, reemplazarla por sentencias INSERT, UPDATE y DELETE separadas, ya que MERGE "
            f"tiene errores conocidos en SQL Server y dificulta controlar cada operación.",
        ), _limpiar_nombre(match.group(1)) if match.group(1) else None))
    return hallazgos


def _validar_hints(texto: str, limpio: str) -> List[Hallazgo]:
    return [
        _con_elemento(_hallazgo(
            texto,
            match.start(),
            "HINT_PLAN_PROHIBIDO",
            f"Se verificó el uso de '{match.group(0)}', que le indica al motor de base de datos cómo "
            f"ejecutar la consulta. Retirarlo, ya que no está permitido forzar al motor y es el "
            f"optimizador quien decide el mejor plan de ejecución.",
        ), " ".join(match.group(0).split()))
        for match in re.finditer(_HINTS_PROHIBIDOS, limpio, re.IGNORECASE)
    ]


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


def _validar_openxml(texto: str, limpio: str) -> List[Hallazgo]:
    """sp_xml_preparedocument (OPENXML): usar .nodes() y .value(). Una observación con todas (usuaria, 11 nov.)."""
    agrupado = openxml_agrupado(limpio, lambda posicion: _linea(texto, posicion))
    if not agrupado:
        return []
    posicion, mensaje, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "OPENXML_EN_LUGAR_DE_METODOS_NATIVOS", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # «Ver en el código» recorre cada sp_xml_preparedocument
    return [hallazgo]


def _validar_hints_bloqueo(texto: str, limpio: str) -> List[Hallazgo]:
    """UPDLOCK, HOLDLOCK, TABLOCK...: fuerzan al motor a bloquear; no se permiten."""
    hallazgos = []
    for match in re.finditer(r"\b(" + "|".join(_HINTS_BLOQUEO) + r")\b", limpio, re.IGNORECASE):
        # Solo dentro del paréntesis de hints de una tabla: WITH (UPDLOCK, HOLDLOCK) o (UPDLOCK).
        abre = limpio.rfind("(", 0, match.start())
        previo = limpio[abre + 1:match.start()] if abre >= 0 else None
        if previo is None or not re.fullmatch(r"[\sA-Za-z,]*", previo):
            continue
        if any(palabra.upper() not in _HINTS_DE_TABLA for palabra in re.findall(r"[A-Za-z]+", previo)):
            continue
        if hint_en_temporal(limpio, abre):
            continue  # en una temporal o variable de tabla no bloquea a otros procesos
        hint = match.group(1).upper()
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(1), "HINT_BLOQUEO_PROHIBIDO",
            f"Se detectó el uso de '{hint}', que {_HINTS_BLOQUEO[hint]}. {_ACCION_HINT_BLOQUEO}",
        ), hint, _HINTS_BLOQUEO[hint]))
    for posicion, instruccion in niveles_de_aislamiento(limpio):
        hallazgos.append(_con_elemento(_hallazgo(
            texto, posicion, "HINT_BLOQUEO_PROHIBIDO",
            f"Se detectó el uso de '{instruccion}', que {QUE_HACE_EL_AISLAMIENTO}. {_ACCION_HINT_BLOQUEO}",
        ), instruccion, QUE_HACE_EL_AISLAMIENTO))
    return hallazgos


_ACCION_HINT_BLOQUEO = (
    "Se recomienda retirarlo y dejar que el motor gestione los bloqueos, ya que forzarlo no está permitido por las "
    "buenas prácticas y detiene a los demás procesos que usan la tabla."
)


# Palabras que pueden seguir al nombre de una tabla y que no son un alias.
_NO_ALIAS = (
    "WITH|ON|WHERE|INNER|LEFT|RIGHT|FULL|CROSS|OUTER|JOIN|GROUP|ORDER|UNION|EXCEPT|"
    "INTERSECT|HAVING|OPTION|SET|FOR|INTO|PIVOT|UNPIVOT|APPLY|AND|OR|WHEN|THEN|ELSE|END"
)


def _tiene_nolock_despues(texto: str, posicion: int) -> bool:
    """
    WITH(NOLOCK) justo después de la tabla o de su alias (no más adelante en el código). READUNCOMMITTED
    es lo mismo que NOLOCK.
    """
    return bool(re.match(
        rf"(?:\s+(?:AS\s+)?(?!(?:{_NO_ALIAS})\b)[A-Za-z_@#][\w$#]*)?\s*(?:WITH\s*)?\(\s*(?:NOLOCK|READUNCOMMITTED)\b",
        texto[posicion:], re.IGNORECASE,
    ))


# Sugerencias de bloqueo que SQL Server rechaza junto con NOLOCK (probadas una por una en SQLEXPRESS: error 1047, o 650
# con READPAST). NOWAIT sí se puede combinar.
_BLOQUEOS_SIN_NOLOCK = frozenset(_HINTS_BLOQUEO) - {"NOWAIT"}


def _tiene_bloqueo_despues(limpio: str, posicion: int) -> bool:
    """
    La tabla ya lleva UPDLOCK, HOLDLOCK u otra sugerencia de bloqueo: primero se pide retirarla (HINT_BLOQUEO_PROHIBIDO,
    alto) y, mientras esté, no se sugiere NOLOCK, ya que los dos juntos dan error. Al retirarla, la observación de
    NOLOCK vuelve a salir (usuaria, 10 dic., PRB10 Logistica.PA_SiniestroCab_Ins_Siniestro).
    """
    pistas = re.match(
        rf"(?:\s+(?:AS\s+)?(?!(?:{_NO_ALIAS})\b)[A-Za-z_@#][\w$#]*)?\s*(?:WITH\s*)?\(([^()]*)\)",
        limpio[posicion:], re.IGNORECASE,
    )
    if not pistas:
        return False
    return any(nombre.upper() in _BLOQUEOS_SIN_NOLOCK for nombre in re.findall(r"[A-Za-z_]\w*", pistas.group(1)))


# Palabras del nombre que indican una tabla de constantes o de productos.
_PALABRAS_CONSTANTES = {"constante", "constantes"}
# dbo.Producto en la Caja es la tabla de cuentas con su saldo (nSaldo), no un catálogo: se recomienda «evaluar» el
# NOLOCK como en Captaciones, no «agregarlo» (usuaria, 1 dic.; Pa_CapGetDatosCuentaCTS quitó el NOLOCK a propósito).
_PALABRAS_PRODUCTOS: set = set()


def _modificaciones(limpio: str) -> List[tuple]:
    """
    (inicio, fin, tabla o alias modificado) de cada UPDATE y DELETE. La sentencia termina en «;» o
    donde empieza la siguiente (el SET es parte del UPDATE), así sirve aunque el código no use «;».
    """
    referencia = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"
    resultado = []
    for modificacion in re.finditer(rf"(?<![\w@#$])(?:UPDATE|DELETE(?:\s+FROM)?)\s+(?:TOP\s*\([^)]*\)\s*)?({referencia})",
                                    limpio, re.IGNORECASE):
        fin = len(limpio)
        for siguiente in _INICIO_O_SELECT.finditer(limpio, modificacion.end()):
            tramo = limpio[modificacion.end():siguiente.start()]
            if re.match(r"\s*SET\b", limpio[siguiente.start():], re.IGNORECASE):
                continue
            # Un SELECT dentro de paréntesis es una subconsulta del UPDATE/DELETE, no otra sentencia.
            if tramo.count("(") > tramo.count(")"):
                continue
            fin = siguiente.start()
            break
        resultado.append((modificacion.start(), fin, _limpiar_nombre(modificacion.group(1)).lower()))
    return resultado


# Inicio de la siguiente sentencia, contando también un SELECT al comienzo de una línea.
_INICIO_O_SELECT = re.compile(
    r";|\bGO\b|^\s*(?=(?:SELECT|INSERT|UPDATE|DELETE|DECLARE|SET|IF|ELSE|END|BEGIN|RETURN|CREATE|DROP|"
    r"TRUNCATE|EXEC|EXECUTE|WHILE|MERGE|WITH)\b)",
    re.IGNORECASE | re.MULTILINE,
)


def _palabras_del_nombre(nombre: str) -> List[str]:
    """Palabras de un nombre de tabla: separa por _ y por mayúsculas (CuentaMov → cuenta, mov)."""
    tabla = nombre.split(".")[-1].strip("[]")
    return [p.lower() for parte in tabla.split("_") for p in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", parte)]


def _tablas_que_actualiza(limpio: str) -> set:
    """
    Tablas físicas que el procedimiento ACTUALIZA o BORRA (UPDATE, DELETE, MERGE), por su nombre simple y con el alias
    resuelto en su propia sentencia (UPDATE A … FROM dbo.CuentaSueldo A). Leerlas con NOLOCK puede traer un saldo,
    estado o correlativo sin confirmar y grabarlo: probado en su SQLEXPRESS (usuaria, 1 dic.: con NOLOCK se leyó un
    saldo de 6,000 que nunca existió; el depósito hizo ROLLBACK y el saldo real era 1,000). Un INSERT no cuenta: leer
    las filas pasadas de una tabla de registro (Mov, MovCap) con NOLOCK no cambia ningún saldo. Solo Procedimientos:
    los reportes solo leen y llevan NOLOCK en toda tabla física (usuaria, 1 dic.).
    """
    actualizadas = {_objetivo_real(limpio[inicio:fin], objetivo) for inicio, fin, objetivo in _modificaciones(limpio)}
    referencia = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"
    for fusion in re.finditer(rf"(?<![\w@#$])MERGE(?:\s+INTO)?\s+({referencia})", limpio, re.IGNORECASE):
        actualizadas.add(_nombre_simple(fusion.group(1)))
    return {tabla for tabla in actualizadas if not tabla.startswith(("#", "@"))}


def _nombre_simple(nombre: str) -> str:
    return re.split(r"\s*\.\s*", _limpiar_nombre(nombre))[-1].strip("[]\"").lower()


def _objetivo_real(sentencia: str, objetivo: str) -> str:
    """La tabla que modifica un UPDATE/DELETE, por su nombre simple: resuelve el alias en su propia sentencia
    (UPDATE A … FROM dbo.CuentaSueldo A) y la tabla derivada (UPDATE Y … JOIN (SELECT … FROM T …) Y)."""
    referencia = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"
    simple = _nombre_simple
    real = simple(objetivo)
    for origen in re.finditer(rf"\b(?:FROM|JOIN)\s+({referencia})\s+(?:WITH\s*\([^)]*\)\s*)?(?:AS\s+)?"
                              rf"([A-Za-z_]\w*)", sentencia, re.IGNORECASE):
        if origen.group(2).lower() == simple(objetivo):
            real = simple(origen.group(1))
    # «UPDATE Y … JOIN (SELECT … FROM CAPTACIONES.CAP_CTS_SUELDOS WHERE …) Y»: el alias es una subconsulta y el
    # UPDATE modifica la tabla de su FROM (probado en su SQLEXPRESS; usuaria, 2 dic., PA_NET_CCEExtArchivoRecep).
    for cierre in re.finditer(rf"\)\s*(?:AS\s+)?{re.escape(simple(objetivo))}\b", sentencia, re.IGNORECASE):
        profundidad, apertura = 0, None
        for indice in range(cierre.start(), -1, -1):
            profundidad += {")": 1, "(": -1}.get(sentencia[indice], 0)
            if profundidad == 0:
                apertura = indice
                break
        interior = sentencia[apertura + 1:cierre.start()] if apertura is not None else ""
        tabla = re.match(rf"\s*SELECT\b[\s\S]*?\bFROM\s+({referencia})", interior, re.IGNORECASE)
        if tabla:
            real = simple(tabla.group(1))
    return real


def _es_tabla_de_consulta(palabras: set) -> bool:
    """Constantes (Constante, ConsSistema, ConstSistema) y productos: tablas que en un procedimiento solo se
    consultan. ConstSistema también en mayúsculas (CONSTSISTEMA), donde no se separa en palabras (7 nov.)."""
    return (bool(palabras & (_PALABRAS_CONSTANTES | _PALABRAS_PRODUCTOS | {"constsistema", "conssistema"}))
            or {"cons", "sistema"} <= palabras or {"const", "sistema"} <= palabras)


# Desde 3 tablas, la pantalla las muestra como cajitas (opción A de la usuaria, 8 nov.); igual en el frontend.
TABLAS_EN_CAJITAS = 3


def _problema_varias_tablas(tablas: List[str]) -> str:
    """«…sobre las tablas físicas A y B…» o, desde 3, «…sobre las siguientes tablas físicas…: A; B; C.»."""
    if len(tablas) >= TABLAS_EN_CAJITAS:
        return (f"Se identificaron consultas de lectura sobre las siguientes tablas físicas sin utilizar WITH "
                f"(NOLOCK): {'; '.join(tablas)}.")
    return (f"Se identificaron consultas de lectura sobre las tablas físicas {', '.join(tablas[:-1])} y {tablas[-1]} "
            f"sin utilizar WITH (NOLOCK).")


def _mensaje_consulta_sin_nolock(tablas: List[str]) -> str:
    """Texto de la usuaria (6 nov.); con varias tablas, una sola observación."""
    if len(tablas) == 1:
        return (f"Se identificó una consulta de lectura sobre la tabla física {tablas[0]} sin utilizar WITH (NOLOCK). "
                f"Se recomienda agregar WITH (NOLOCK) a la tabla física (ej.: FROM {tablas[0]} WITH (NOLOCK)), para "
                f"evitar que la consulta quede esperando mientras otros procesos mantienen bloqueados sus registros.")
    return (f"{_problema_varias_tablas(tablas)} "
            f"Se recomienda agregar WITH (NOLOCK) a cada tabla física (ej.: FROM {tablas[0]} WITH (NOLOCK)), para "
            f"evitar que la consulta quede esperando mientras otros procesos mantienen bloqueados sus registros.")


def _mensaje_nolock_por_evaluar(tablas: List[str]) -> str:
    """Texto de la usuaria (7 nov.); con varias tablas, una sola observación."""
    if len(tablas) == 1:
        return (f"Se identificó una consulta de lectura sobre la tabla física {tablas[0]} sin utilizar WITH (NOLOCK). "
                f"Se recomienda evaluar agregar WITH (NOLOCK) a la tabla física (ej.: FROM {tablas[0]} WITH (NOLOCK)), "
                f"para evitar esperas por bloqueos durante la lectura, validando que su uso no afecte la consistencia "
                f"de los datos consultados.")
    return (f"{_problema_varias_tablas(tablas)} "
            f"Se recomienda evaluar agregar WITH (NOLOCK) a cada tabla física (ej.: FROM {tablas[0]} WITH (NOLOCK)), "
            f"para evitar esperas por bloqueos durante la lectura, validando que su uso no afecte la consistencia de "
            f"los datos consultados.")


def _ctes_de_modificacion(limpio: str) -> List[Tuple[int, int]]:
    """
    (inicio, fin) de las CTE que alimentan un UPDATE, DELETE o MERGE («WITH candidatos AS (SELECT … FROM T) UPDATE
    o … JOIN candidatos»): sus tablas deciden qué filas se modifican, igual que el FROM del UPDATE (usuaria, 7 dic.,
    PRB03 PA_EventoOutbox_Sel_Claim: con NOLOCK dos procesos podían tomar el mismo evento).
    """
    resultado = []
    cabecera = re.compile(r"\s*(\[[^\]]+\]|[A-Za-z_][\w$#]*)\s*(?:\([^()]*\)\s*)?AS\s*\(", re.IGNORECASE)
    for inicio in re.finditer(r"(?<![\w@#$])WITH(?=\s)", limpio, re.IGNORECASE):
        posicion = inicio.end()
        while True:
            definicion = cabecera.match(limpio, posicion)
            if not definicion:
                break
            profundidad, indice = 1, definicion.end()
            while indice < len(limpio) and profundidad:
                profundidad += {"(": 1, ")": -1}.get(limpio[indice], 0)
                indice += 1
            posicion = indice
            coma = re.match(r"\s*,", limpio[posicion:])
            if not coma:
                break
            posicion += coma.end()
        if posicion > inicio.end() and re.match(r"\s*(?:UPDATE|DELETE|MERGE)\b", limpio[posicion:], re.IGNORECASE):
            resultado.append((inicio.start(), posicion))
    return resultado


def _nombres_de_cte(limpio: str) -> Set[str]:
    """Nombres de las CTE (WITH C AS (...), D (a, b) AS (...)): en un FROM no son tablas físicas."""
    return {
        m.group(1).strip("[]").lower()
        for m in re.finditer(r"(?:\bWITH|,)\s*(\[[^\]]+\]|[A-Za-z_][\w$#]*)\s*(?:\([^()]*\)\s*)?AS\s*\(",
                             limpio, re.IGNORECASE)
    }


# Lo que va después de FROM y no es una tabla física: vistas del sistema y las tablas de un trigger.
_NO_SON_TABLAS_FISICAS = re.compile(r"^(?:sys|information_schema)\.|^(?:inserted|deleted)$", re.IGNORECASE)


def _agrupar_tablas(texto: str, regla: str, casos: List[Tuple[int, str]], mensaje) -> Hallazgo:
    """Una sola observación con todas las tablas; las líneas se recorren con la barra «1 de N»."""
    # dbo.Areas, dbo.AREAS y [dbo].[Areas] son la misma tabla: una vez, como se escribió primero (sin corchetes).
    unicas: Dict[str, str] = {}
    for _, tabla in casos:
        nombre = re.sub(r"[\[\]\s]", "", tabla)
        unicas.setdefault(nombre.lower(), nombre)
    tablas = list(unicas.values())
    hallazgo = _hallazgo(texto, casos[0][0], regla, mensaje(tablas))
    lineas = sorted({_linea(texto, posicion) for posicion, _ in casos})
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return hallazgo


def _validar_nolock_tablas_pesadas(texto: str, limpio: str, es_script: bool = False) -> List[Hallazgo]:
    """
    En los procedimientos de negocio, al leer una tabla física sin WITH(NOLOCK):
    - tablas de consulta (constantes y productos): se pide agregarlo (CONSULTA_SIN_NOLOCK);
    - todas las demás (movimientos, clientes...): se recomienda evaluarlo (NOLOCK_POR_EVALUAR).
    Cada una en una sola observación con todas sus tablas. No aplica a la tabla que se modifica en un UPDATE
    o DELETE, a temporales, CTE, cursores, vistas del sistema ni a las tablas de un trigger.
    """
    hallazgos = []
    consultas: List[Tuple[int, str]] = []    # (posición, tabla) de las tablas de consulta sin NOLOCK
    por_evaluar: List[Tuple[int, str]] = []  # (posición, tabla) de las demás tablas sin NOLOCK
    referencia = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"
    modificaciones = _modificaciones(limpio)
    actualizadas = _tablas_que_actualiza(limpio)
    # UPDATE/DELETE de una tabla física: sus tablas del FROM/JOIN (y subconsultas) deciden qué filas y con qué valores
    # se modifican; con NOLOCK se podría modificar según datos sin confirmar (usuaria, 7 dic., UpdMantenimientoCta_SP:
    # «UPDATE B … FROM dbo.CaptaCPFProgresivo A JOIN dbo.CaptaPlan B»). Si modifica una temporal, es una lectura.
    escrituras_fisicas = [(inicio, fin) for inicio, fin, objetivo in modificaciones
                          if not _objetivo_real(limpio[inicio:fin], objetivo).startswith(("#", "@"))]
    # La CTE que alimenta el UPDATE/DELETE cuenta como parte de él, si modifica una tabla física.
    inicios_fisicos = {inicio for inicio, _ in escrituras_fisicas}
    escrituras_fisicas += [(inicio, fin) for inicio, fin in _ctes_de_modificacion(limpio)
                           if fin + len(limpio[fin:]) - len(limpio[fin:].lstrip()) in inicios_fisicos
                           or re.match(r"\s*MERGE\b", limpio[fin:], re.IGNORECASE)]
    ctes = _nombres_de_cte(limpio)
    # Solo scripts de datos: tablas físicas en las que el script INSERTA (posición del INSERT, nombre simple). Leerlas
    # DESPUÉS del INSERT (el MAX del Id recién grabado, el IF NOT EXISTS de la siguiente constante) con NOLOCK traería
    # filas sin confirmar de otras sesiones (usuaria, 7 dic., 62PSO2026_Constante: «INSERT INTO Seguridad.M_Contenedor
    # …» y luego «SELECT MAX(nIdConten) FROM Seguridad.M_Contenedor»). Leerlas ANTES del INSERT sigue igual. En los
    # procedimientos un INSERT no cuenta (ver _tablas_que_actualiza).
    insertadas = [] if not es_script else [(insercion.start(), _nombre_simple(insercion.group(1)))
                  for insercion in re.finditer(rf"(?<![\w@#$])INSERT\s+(?:INTO\s+)?({referencia})", limpio, re.IGNORECASE)
                  if not insercion.group(1).lstrip().startswith(("#", "@"))]
    # Sin @, # ni $ delante: @From o @Join son variables, no la palabra FROM o JOIN (usuaria, 17 nov.: en
    # «SELECT @From AS cFrom» se leía la tabla física «AS»).
    for match in re.finditer(rf"(?<![\w@#$])(FROM|JOIN)\s+({referencia})", limpio, re.IGNORECASE):
        if re.match(r"\s*\(", limpio[match.end():]):  # función de tabla, no una tabla
            continue
        # FETCH NEXT FROM cursor: es un cursor, no una tabla.
        if re.search(r"\bFETCH\b(?:\s+(?:NEXT|PRIOR|FIRST|LAST|ABSOLUTE\s+\S+|RELATIVE\s+\S+))?\s*$",
                     limpio[max(0, match.start() - 40):match.start()], re.IGNORECASE):
            continue
        tabla = _limpiar_nombre(match.group(2))
        if (_es_temporal(tabla) or _tiene_nolock_despues(limpio, match.end()) or tabla.lower() in ctes
                or _NO_SON_TABLAS_FISICAS.search(tabla) or _tiene_bloqueo_despues(limpio, match.end())):
            continue
        # La tabla que se modifica (UPDATE/DELETE ... FROM) no lleva NOLOCK: se mira el UPDATE o DELETE
        # de esta misma sentencia, aunque el código no use «;».
        alias = re.match(rf"\s+(?:AS\s+)?([A-Za-z_][\w$#]*)", limpio[match.end():])
        nombres = {tabla.lower(), (alias.group(1).lower() if alias else "")}
        if any(inicio <= match.start() < fin and objetivo in nombres for inicio, fin, objetivo in modificaciones):
            continue
        if any(inicio <= match.start() < fin for inicio, fin in escrituras_fisicas):
            continue
        # Tabla que este mismo procedimiento actualiza o borra (saldo, estado, correlativo): no se sugiere NOLOCK.
        if re.split(r"\s*\.\s*", tabla)[-1].strip("[]\"").lower() in actualizadas:
            continue
        # Tabla que el script lee después de insertar en ella: no se sugiere NOLOCK.
        if any(posicion < match.start() and nombre == _nombre_simple(tabla) for posicion, nombre in insertadas):
            continue
        destino = consultas if _es_tabla_de_consulta(set(_palabras_del_nombre(tabla))) else por_evaluar
        destino.append((match.start(2), tabla))
    if consultas:
        hallazgos.append(_agrupar_tablas(texto, "CONSULTA_SIN_NOLOCK", consultas, _mensaje_consulta_sin_nolock))
    if por_evaluar:
        hallazgos.append(_agrupar_tablas(texto, "NOLOCK_POR_EVALUAR", por_evaluar, _mensaje_nolock_por_evaluar))
    return hallazgos


def _validar_update_from_nolock(texto: str, limpio: str) -> List[Hallazgo]:
    """En un UPDATE o DELETE, la tabla física que se modifica no debe llevar WITH(NOLOCK).

    La tabla modificada es la que va después de UPDATE / DELETE [FROM]: su nombre, o el alias
    que se resuelve en el FROM/JOIN. Las demás tablas del JOIN pueden usarlo.
    DELETE desde el 8 dic. (usuaria, PRB05 PA_PagosSeguros_Ins_PagosSegurosDetalleHistorico): comprobado en
    SQL Server, «DELETE B FROM … B WITH(NOLOCK)» toma bloqueos X igual (el NOLOCK se ignora) y
    «DELETE FROM T WITH(NOLOCK)» da el error 1065.
    """
    hallazgos = []
    referencia = rf"{_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}"
    for update in re.finditer(rf"(?<![\w@#$])(?:UPDATE|DELETE(?:\s+FROM)?)\s+(?:TOP\s*\([^)]*\)\s*)?({referencia})",
                              limpio, re.IGNORECASE):
        objetivo = _limpiar_nombre(update.group(1))
        es_delete = limpio[update.start():update.start() + 6].upper() == "DELETE"
        # La sentencia termina en ";" o donde empieza la siguiente. Solo el primer SET es del UPDATE: otro SET
        # («SET @dFechaVenc = (SELECT … WITH (NOLOCK))») ya es otra sentencia (usuaria, 21 nov.: falso positivo
        # en MICROSEGURO.Microseguro, FluGenSol_InsPropuesta_SP).
        fin = len(limpio)
        for siguiente in _INICIO_SENTENCIA.finditer(limpio, update.end()):
            es_set = re.match(r"\s*SET\b", limpio[siguiente.start():], re.IGNORECASE)
            # Un DELETE no tiene SET: cualquier sentencia que siga ya es otra.
            if es_delete or not es_set or re.search(r"\bSET\b", limpio[update.end():siguiente.start()], re.IGNORECASE):
                fin = siguiente.start()
                break
        sentencia = limpio[update.start():fin]

        tabla, posicion_hint, en_subconsulta = None, None, False
        if _tiene_nolock_despues(limpio, update.end()):  # UPDATE dbo.T WITH(NOLOCK) SET ...
            tabla, posicion_hint = objetivo, update.start(1)
        else:
            # UPDATE alias ... FROM dbo.T alias WITH(NOLOCK)  |  UPDATE dbo.T ... FROM dbo.T WITH(NOLOCK)
            origenes = []
            for origen in re.finditer(rf"(?<![\w@#$])(?:FROM|JOIN)\s+({referencia})", sentencia, re.IGNORECASE):
                # Dentro de paréntesis es una subconsulta: otra lectura de la tabla, no la tabla que se actualiza.
                dentro = sentencia[:origen.start()].count("(") > sentencia[:origen.start()].count(")")
                alias = re.match(rf"\s+(?:AS\s+)?(?!(?:{_NO_ALIAS})\b)([A-Za-z_][\w$#]*)", sentencia[origen.end():], re.IGNORECASE)
                origenes.append((origen, _limpiar_nombre(origen.group(1)), dentro, alias.group(1) if alias else ""))
            # La tabla que se actualiza: su nombre, o la del alias (UPDATE s … FROM dbo.Solicitud s).
            tabla_objetivo = next((nombre for _, nombre, dentro, alias in origenes
                                   if not dentro and alias.lower() == objetivo.lower()), objetivo)
            for origen, nombre, dentro, alias in origenes:
                es_objetivo = nombre.lower() in (objetivo.lower(), tabla_objetivo.lower()) or (
                    not dentro and alias.lower() == objetivo.lower())
                if es_objetivo and _tiene_nolock_despues(limpio, update.start() + origen.end()):
                    tabla, posicion_hint, en_subconsulta = nombre, update.start() + origen.start(1), dentro
                    break
        if es_delete and en_subconsulta:
            continue  # la subconsulta de un DELETE no entra (la usuaria pidió solo la tabla que se borra, 8 dic.)
        if tabla and not _es_temporal(tabla) and en_subconsulta:
            # Usuaria, 18 nov.: aquí SQL Server SÍ aplica el NOLOCK (es otra lectura de la tabla). Comprobado en SQL
            # Server: la subconsulta tomó un registro aún no confirmado; al deshacerse, el UPDATE modificó 0 filas.
            hallazgos.append(_con_elemento(_hallazgo(
                texto, posicion_hint, "NOLOCK_EN_SUBCONSULTA_DE_UPDATE",
                f"Se identificó el uso de WITH (NOLOCK) en la subconsulta que selecciona el registro a actualizar en "
                f"la tabla {tabla}. Se recomienda retirar WITH (NOLOCK) de la subconsulta, ya que permite leer datos "
                f"no confirmados.",  # texto de la usuaria (18 nov.)
            ), tabla))
        elif tabla and not _es_temporal(tabla):
            accion, en_la_tabla = (("eliminación", "de la que se eliminan registros") if es_delete
                                   else ("actualización", "que se actualiza"))
            hallazgo = _con_elemento_al_final(tabla, _hallazgo(
                texto, posicion_hint, "NOLOCK_EN_TABLA_FISICA",
                f"Se identificó el uso de WITH (NOLOCK) en la tabla {tabla}, sobre la cual se realiza una "
                f"{accion}. Se recomienda retirar WITH (NOLOCK), ya que SQL Server ignora esta instrucción en "
                f"la tabla {en_la_tabla} y su uso no es una buena práctica.",
            ))
            hallazgo.accion = accion
            hallazgos.append(hallazgo)
    return hallazgos


def _validar_temporales(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    patron = re.compile(
        rf"\b(FROM|JOIN)\s+({_IDENTIFICADOR})(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}}",
        re.IGNORECASE,
    )
    for match in patron.finditer(limpio):
        nombre = match.group(2)
        if _es_temporal(nombre) and _tiene_nolock_despues(limpio, match.end()):
            tipo_temporal = "la variable de tabla" if nombre.startswith("@") else "la tabla temporal"
            hallazgos.append(_con_elemento(_hallazgo(
                texto,
                match.start(2),
                "NOLOCK_EN_TABLA_TEMPORAL",
                f"Se identificó el uso de WITH (NOLOCK) en {tipo_temporal} {nombre}. Se recomienda retirar "
                f"WITH (NOLOCK), ya que las tablas temporales son de uso exclusivo de la sesión que las crea, por "
                f"lo que no requieren esta instrucción para evitar bloqueos entre sesiones.",
            ), nombre))
    return hallazgos


def _validar_order_by_numerico(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for inicio, numeros in order_by_por_posicion(limpio):
        posiciones = ", ".join(numeros)
        hallazgos.append(_con_elemento(_hallazgo(
            texto, inicio, "ORDER_BY_NUMERICO_PROHIBIDO",
            f"Se encontró un ORDER BY por posición de columna (ORDER BY {posiciones}). Escribir "
            f"el nombre de la columna, ya que si cambia el SELECT el orden cambiaría sin notarlo "
            f"(ej.: ORDER BY cNombre).",
        ), "ORDER BY"))
    return hallazgos


def _validar_cast_en_join(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    # La condición del ON termina en el siguiente JOIN, WHERE, GROUP BY, ORDER BY, «;» o donde empieza otra
    # sentencia (aunque el código no use «;»): así un CAST de la consulta siguiente no se toma como del JOIN.
    fin_del_on = (
        r"\bJOIN\b|\bWHERE\b|\bGROUP\s+BY\b|\bORDER\s+BY\b|\bHAVING\b|\bUNION\b|\bEXCEPT\b|\bINTERSECT\b|"
        r"\bOPTION\b|\b(?:CROSS|OUTER)\s+APPLY\b|\bSELECT\b|\bINSERT\b|\bUPDATE\b|\bDELETE\b|\bMERGE\b|"
        r"\bIF\b|\bELSE\b|\bBEGIN\b|\bEND\b|\bSET\b|\bDECLARE\b|\bEXEC(?:UTE)?\b|\bRETURN\b|\bWHILE\b|\bGO\b|;"
    )
    patron = re.compile(rf"\bJOIN\s+({_REFERENCIA})(?:(?!{fin_del_on}).)*?\bON\b", re.IGNORECASE | re.DOTALL)
    fin = re.compile(fin_del_on, re.IGNORECASE)
    ctes = {n.strip("[]").lower() for n in re.findall(
        rf"(?:\bWITH|,)\s*({_IDENTIFICADOR})\s*(?:\([^()]*\)\s*)?AS\s*\(", limpio, re.IGNORECASE)}
    for match in patron.finditer(limpio):
        tabla = _limpiar_nombre(match.group(1))
        termina = fin.search(limpio, match.end())
        # El ELSE y el END de un CASE del ON no cierran la condición: se busca el siguiente fin con los CASE cerrados.
        while termina and termina.group(0).upper() in ("ELSE", "END") and (
            len(re.findall(r"\bCASE\b", limpio[match.end():termina.start()], re.IGNORECASE))
            > len(re.findall(r"\bEND\b", limpio[match.end():termina.start()], re.IGNORECASE))
        ):
            termina = fin.search(limpio, termina.end())
        condicion = _primera_condicion(limpio[match.end():termina.start() if termina else len(limpio)])
        # Tablas de esta consulta (desde su FROM hasta el fin del ON), por alias, para saber de cuál es cada columna.
        froms = [m.start() for m in re.finditer(r"\bFROM\b", limpio[:match.start()], re.IGNORECASE)]
        desde = froms[-1] if froms else 0
        tablas = _tablas_por_alias(limpio[desde:termina.start() if termina else len(limpio)])
        # También TRY_CAST y TRY_CONVERT: impiden usar el índice igual (caso de la usuaria, 8 nov.).
        for conversion in re.finditer(r"\b((?:TRY_)?(?:CAST|CONVERT))\s*\(", condicion, re.IGNORECASE):
            # Solo si convierte una columna: CAST(GETDATE() AS DATE) o CAST(@dFecha AS DATE) no impiden
            # usar los índices de la tabla.
            argumento = _contenido_entre_parentesis(condicion, conversion.end() - 1)
            if not _usa_columna(argumento, conversion.group(1)):
                continue
            # Solo en columnas de tablas físicas (pedido de la usuaria, 7 nov.): en una temporal, variable de tabla
            # o CTE no se observa.
            if not _convierte_columna_fisica(argumento, conversion.group(1), tablas, ctes):
                continue
            # CAST(B.dFecCamb AS DATE) / CONVERT(DATE, B.dFecCamb): una columna de fecha y hora pasada a DATE sí usa el
            # índice (comprobado en SQL Server, 18 nov.; usuaria, 25 nov., PA_PagosSeguros_Ins_PagosSeguros).
            if _fecha_a_date(argumento, conversion.group(1)):
                continue
            hallazgos.append(_con_elemento(_hallazgo(
                texto, match.end() + conversion.start(), "CAST_EN_JOIN_PROHIBIDO",
                # «Qué hacer»: texto de la usuaria (8 nov.).
                f"Se identificó un {conversion.group(1).upper()} en la condición del JOIN con la tabla {tabla}. Evitar "
                f"el uso de CAST o CONVERT en las condiciones del JOIN, ya que puede dificultar el aprovechamiento de "
                f"los índices. Se recomienda evaluar la conversión previa mediante una variable o tabla temporal, "
                f"antes de realizar la unión.",
            ), tabla, conversion.group(1).upper()))
            break  # una observación por JOIN
    return hallazgos


_COLUMNA = r"(?:\[?\w+\]?\s*\.\s*)*\[?(?P<col>\w+)\]?"


def _fecha_a_date(argumento: str, funcion: str) -> bool:
    """CAST(col AS DATE) o CONVERT(DATE, col[, estilo]) con una columna de fecha y hora por su nombre (dFecha, dtAlta,
    cualquier nombre con «Fec» que no tenga prefijo de texto, número o bit), igual que la excepción del validador."""
    arg = argumento.strip()
    if funcion.upper().endswith("CAST"):
        convertida = re.fullmatch(rf"{_COLUMNA}\s+AS\s+DATE", arg, re.IGNORECASE)
    else:
        convertida = re.fullmatch(rf"DATE\s*,\s*{_COLUMNA}(?:\s*,\s*\d+)?", arg, re.IGNORECASE)
    if not convertida:
        return False
    nombre = convertida.group("col")
    if re.match(r"dt?[A-Z]", nombre):
        return True
    return "fec" in nombre.lower() and not re.match(r"[cnb][A-Z]", nombre)


_CORTE_DE_CONDICION = re.compile(r"\(|\)|\b(?:AND|OR|BETWEEN|CASE|END)\b", re.IGNORECASE)


def _primera_condicion(condicion: str) -> str:
    """Solo la condición del ON (ON a.x = b.x): lo que sigue desde el primer AND u OR ya no se revisa.

    No cortan el AND de un BETWEEN ni los AND/OR dentro de paréntesis o de un CASE.
    """
    profundidad, casos, en_between = 0, 0, False
    for token in _CORTE_DE_CONDICION.finditer(condicion):
        palabra = token.group(0).upper()
        if palabra == "(":
            profundidad += 1
        elif palabra == ")":
            profundidad -= 1
        elif profundidad > 0:
            continue
        elif palabra == "CASE":
            casos += 1
        elif palabra == "END" and casos:
            casos -= 1
        elif casos:
            continue
        elif palabra == "BETWEEN":
            en_between = True
        elif palabra == "AND" and en_between:
            en_between = False
        elif palabra in ("AND", "OR"):
            return condicion[:token.start()]
    return condicion


_NO_SON_COLUMNAS = {"AS", "NULL", "AND", "OR", "NOT", "CASE", "WHEN", "THEN", "ELSE", "END", "IS", "IN", "LIKE"}


_NO_ES_ALIAS = {"ON", "WITH", "INNER", "LEFT", "RIGHT", "FULL", "CROSS", "OUTER", "JOIN", "WHERE", "GROUP",
                "ORDER", "UNION", "OPTION", "APPLY", "AS", "SELECT", "SET"}


def _tablas_por_alias(tramo: str) -> Dict[str, str]:
    """{alias o nombre en minúsculas: tabla} de las tablas del FROM/JOIN del tramo de una consulta."""
    tablas: Dict[str, str] = {}
    for m in re.finditer(rf"\b(?:FROM|JOIN)\s+({_REFERENCIA})(?:\s+(?:AS\s+)?([A-Za-z_][\w$]*))?", tramo, re.IGNORECASE):
        tabla = _limpiar_nombre(m.group(1))
        tablas[tabla.lower()] = tabla
        tablas[tabla.split(".")[-1].strip("[]").lower()] = tabla
        if m.group(2) and m.group(2).upper() not in _NO_ES_ALIAS:
            tablas[m.group(2).lower()] = tabla
    return tablas


def _convierte_columna_fisica(argumento: str, funcion: str, tablas: Dict[str, str], ctes: Set[str]) -> bool:
    """¿El CAST/CONVERT convierte una columna de una tabla física (no temporal, variable de tabla ni CTE)?"""
    if funcion.upper() in ("CONVERT", "TRY_CONVERT"):
        partes = [p for p, _ in _separar_por_comas(argumento)]
        dato = partes[1] if len(partes) > 1 else argumento
    else:
        dato = re.split(r"\bAS\b", argumento, maxsplit=1, flags=re.IGNORECASE)[0]
    dato = re.sub(r"\b[A-Za-z_]\w*\s*(?=\()", " ", dato)  # fuera los nombres de función

    def es_fisica(tabla: str) -> bool:
        return not _es_temporal(tabla) and tabla.split(".")[-1].strip("[]").lower() not in ctes

    distintas = set(tablas.values())
    # alias.columna o tabla.columna (también dbo.Tabla.columna): todo lo que va antes del último punto.
    for referencia in re.findall(
            r"(?<![@#\w])([A-Za-z_\[][\w\]]*(?:\s*\.\s*[A-Za-z_\[][\w\]]*)*)\s*\.\s*[A-Za-z_\[][\w\]]*", dato):
        nombre = re.sub(r"[\s\[\]]", "", referencia).lower()
        tabla = tablas.get(nombre) or tablas.get(nombre.split(".")[-1])
        if tabla and es_fisica(tabla):
            return True
    # Columna sin alias: solo se sabe de qué tabla es si en la consulta hay una sola.
    sueltas = re.findall(r"(?<![@#\w.])[A-Za-z_\[][\w\]]*(?!\s*\.)", dato)
    if any(s.upper() not in _NO_SON_COLUMNAS for s in sueltas) and len(distintas) == 1:
        return es_fisica(next(iter(distintas)))
    return False


def _usa_columna(argumento: str, funcion: str) -> bool:
    """¿El dato que convierte un CAST(dato AS tipo) / CONVERT(tipo, dato) tiene alguna columna?"""
    if funcion.upper() in ("CONVERT", "TRY_CONVERT"):
        partes = [p for p, _ in _separar_por_comas(argumento)]
        dato = partes[1] if len(partes) > 1 else argumento
    else:
        dato = re.split(r"\bAS\b", argumento, maxsplit=1, flags=re.IGNORECASE)[0]
    # Fuera: nombres de función (GETDATE(), DAY(...)), variables, números y textos.
    sin_funciones = re.sub(r"\b[A-Za-z_]\w*\s*(?=\()", " ", dato)
    restos = re.findall(r"(?<![@#\w])[A-Za-z_\[][\w\]]*(?:\s*\.\s*[A-Za-z_\[][\w\]]*)*", sin_funciones)
    return any(r.upper() not in _NO_SON_COLUMNAS for r in restos)


# Cláusulas que indican en qué parte de la sentencia está un COLLATE.
_CLAUSULAS_COLLATE = re.compile(
    r"\b(WHERE|ON|HAVING|SELECT|FROM|JOIN|GROUP|ORDER|SET|VALUES|TABLE|DECLARE|RETURNS)\b",
    re.IGNORECASE,
)


# «Qué hacer» de SELECT * con el texto de la usuaria (2 nov.).
_ACCION_SELECT_ESTRELLA = (
    "Definir explícitamente las columnas necesarias y evitar el uso de SELECT *, ya que recuperar columnas que no "
    "se utilizan aumenta el consumo de recursos y puede afectar el rendimiento (ej.: {ejemplo})."
)


def _validar_sentencias(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    # Cada SELECT seguido de INTO sin pasar por otra sentencia ni por su FROM: así se
    # detecta también justo después de BEGIN o de una sentencia sin ";". Las subconsultas entre
    # paréntesis no cuentan: SELECT (SELECT MAX(n) FROM B) AS nMax INTO #C sigue siendo un SELECT INTO.
    # Una palabra con @, # o $ delante es una variable (@Into, @From…), no una instrucción (usuaria, 17 nov.:
    # «DECLARE @Into VARCHAR(50)… SELECT @Into AS cDato» se leía como SELECT INTO a la tabla «AS»).
    for match in re.finditer(
        r"(?is)(?<![\w@#$])(SELECT)\b(?:(?!(?<![\w@#$])(?:SELECT|INSERT|MERGE|OUTPUT|FROM|UPDATE|DELETE|FETCH|GO)\b|;).)*?"
        r"(?<![\w@#$])INTO\b\s*([#@]?[\w\[\].]*)",
        sin_parentesis_cerrados(limpio),
    ):
        destino = match.group(2).strip()
        tabla = f"la tabla {destino}" if destino else "una tabla temporal"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(1), "SELECT_INTO_PROHIBIDO",
            f"Se identificó que {tabla} se crea con SELECT INTO. Se recomienda crear primero la tabla con "
            f"CREATE TABLE, indicando sus tipos y COLLATE, y luego llenarla con INSERT INTO seguido del SELECT, "
            f"ya que así se controlan sus tipos de datos.",
        ), destino or None))
    # SELECT *, SELECT DISTINCT * y SELECT TOP 10 / TOP (10) [PERCENT] [WITH TIES] *.
    patron_estrella = (
        r"\bSELECT\s+(?:ALL\s+|DISTINCT\s+)?"
        r"(?:TOP\s*(?:\(\s*[\w@]+\s*\)|\d+)\s*(?:PERCENT\s+)?(?:WITH\s+TIES\s+)?)?\*"
    )
    for match in re.finditer(patron_estrella, limpio, re.IGNORECASE):
        if en_exists(limpio, match.start()):
            continue  # dentro de un EXISTS es otra observación, en bajo (usuaria, 7 dic.)
        tabla = _tabla_del_from(limpio, match.start())
        de = f" de {tabla}" if tabla else ""
        hallazgos.append(marcar_select_estrella(_hallazgo(
            texto, match.start(), "SELECT_ESTRELLA_PROHIBIDO",
            f"Se identificó que se están consultando todas las columnas{de} mediante SELECT *. "
            f"{_ACCION_SELECT_ESTRELLA.format(ejemplo='SELECT cNombre, dFecha')}",
        ), tabla))
    # «SELECT ROW_NUMBER() OVER (…) AS NRO, * FROM #T»: el * después de una coma (usuaria, 8 nov.).
    for posicion, tabla in estrellas_tras_coma(limpio):
        hallazgos.append(marcar_select_estrella(_hallazgo(
            texto, posicion, "SELECT_ESTRELLA_PROHIBIDO",
            f"Se identificó que se están consultando todas las columnas de {tabla or 'la consulta'} mediante *.",
        ), tabla))
    # SELECT c.*: todas las columnas de la tabla del alias c.
    for match in re.finditer(r"(?<![\w.@#])([A-Za-z_]\w*)\s*\.\s*\*(?=\s*(?:,|\bFROM\b|\bINTO\b))", limpio, re.IGNORECASE):
        alias = match.group(1)
        patron_origen = re.compile(
            rf"\b(?:FROM|JOIN)\s+({_IDENTIFICADOR}(?:\s*\.(?:\s*\.)?\s*{_IDENTIFICADOR}){{0,2}})\s+(?:AS\s+)?{re.escape(alias)}\b",
            re.IGNORECASE,
        )
        # El FROM del alias va después del «c.*»: se busca hacia adelante, hasta la siguiente sentencia (sin «;», la
        # sentencia era un bloque grande y tomaba un «TipoCambio a» anterior; usuaria, 22 nov.).
        siguiente = _INICIO_SENTENCIA.search(limpio, match.end())
        adelante = limpio[match.end():siguiente.start() if siguiente else len(limpio)]
        origen = patron_origen.search(adelante) or patron_origen.search(_sentencia_de(limpio, match.start()))
        tabla = _limpiar_nombre(origen.group(1)) if origen else alias
        hallazgos.append(marcar_select_estrella(_hallazgo(
            texto, match.start(), "SELECT_ESTRELLA_PROHIBIDO",
            f"Se identificó que se están consultando todas las columnas de {tabla} mediante SELECT {alias}.*. "
            f"{_ACCION_SELECT_ESTRELLA.format(ejemplo=f'SELECT {alias}.cNombre, {alias}.dFecha')}",
        ), tabla))
    for match in re.finditer(r"([\w.\[\]@#]+)\s+COLLATE\s+\w+", limpio, re.IGNORECASE):
        # La cláusula que manda es la más cercana al COLLATE (puede haber un ON antes del WHERE). Una
        # subconsulta ya cerrada (WHERE a IN (SELECT … FROM …) AND c COLLATE …) no cambia la cláusula.
        previo = sin_parentesis_cerrados(limpio[:match.start()])
        clausulas = _CLAUSULAS_COLLATE.findall(previo[previo.rfind(";") + 1:])
        ultima = clausulas[-1].upper() if clausulas else ""
        if ultima not in {"WHERE", "ON", "HAVING"}:
            continue
        clausula = "del JOIN" if ultima == "ON" else f"del {ultima}"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(1), "COLLATE_EN_PREDICADO",
            f"Se detectó un COLLATE sobre {match.group(1)} en la condición {clausula}. Definir "
            f"el COLLATE al crear la tabla temporal y no en la condición, ya que en el WHERE o en el JOIN impide "
            f"usar los índices y vuelve lenta la consulta.",
        ), match.group(1), clausula.split()[-1]))
    for match in re.finditer(r"\bSTUFF\s*\([\s\S]*?\bFOR\s+XML\s+PATH\b", limpio, re.IGNORECASE):
        tabla = _tabla_del_from(limpio, match.start())
        sobre = f" sobre la tabla {tabla}" if tabla else ""
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "STUFF_FOR_XML_PATH_PROHIBIDO",
            f"Se identificó una concatenación con STUFF y FOR XML PATH{sobre}. Emplear STRING_AGG, "
            f"ya que es la función nativa para concatenar valores y es más simple y rápida "
            f"(ej.: STRING_AGG(cNombre, ',')).",
        ), tabla or None))
    for match in re.finditer(r"\b(?:dbo\.)?FN_SPLIT\s*\(\s*([^,)]*)", limpio, re.IGNORECASE):
        dato = match.group(1).strip()
        sobre = f" para dividir {dato}" if dato.startswith("@") else " para dividir textos"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "FN_SPLIT_PROHIBIDO",
            f"Se verificó el uso de la función dbo.FN_SPLIT{sobre}. Se recomienda usar STRING_SPLIT, ya que es la "
            f"función nativa de SQL Server y mejora el rendimiento (ej.: SELECT value FROM "
            f"STRING_SPLIT(@cLista, ',')).",
        ), dato if dato.startswith("@") else "un texto"))
    for match in re.finditer(r"\b(LTRIM\s*\(\s*RTRIM|RTRIM\s*\(\s*LTRIM)\s*\(", limpio, re.IGNORECASE):
        # Lo que va dentro puede tener otras funciones (LTRIM(RTRIM(REPLACE(@cDoc, 'a', '')))): se lee
        # respetando sus paréntesis. Una columna o variable se nombra tal cual; una expresión larga, por su
        # primera función («REPLACE(...)»), para no copiar toda la fórmula.
        contenido = texto[match.end():match.end() + len(_contenido_entre_parentesis(limpio, match.end() - 1))].strip()
        if re.fullmatch(r"[\w@#.\[\]]+", contenido):
            dato = contenido
        else:
            funcion = re.match(r"(\w+)\s*\(", contenido)
            dato = f"{funcion.group(1).upper()}(...)" if funcion else "cNombre"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "LTRIM_RTRIM_PROHIBIDO",
            f"Se identificó la combinación de LTRIM y RTRIM sobre {dato} para quitar espacios. Se recomienda "
            f"usar TRIM, ya que hace lo mismo en una sola función y le da más legibilidad al código "
            f"(ej.: TRIM({dato})).",
        ), dato))
    return hallazgos


def _contenido_entre_parentesis(texto: str, apertura: int) -> str:
    """Texto dentro del paréntesis que abre en `apertura`, respetando anidados y cadenas ('(')."""
    profundidad, en_cadena = 0, False
    for indice in range(apertura, len(texto)):
        caracter = texto[indice]
        if caracter == "'":
            en_cadena = not en_cadena
        elif en_cadena:
            continue
        elif caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad -= 1
            if profundidad == 0:
                return texto[apertura + 1:indice]
    return texto[apertura + 1:]


def _separar_por_comas(contenido: str) -> List[tuple]:
    """Partes separadas por comas de primer nivel (fuera de paréntesis y cadenas), con su posición."""
    partes, inicio, profundidad, en_cadena = [], 0, 0, False
    for indice, caracter in enumerate(contenido):
        if caracter == "'":
            en_cadena = not en_cadena
        elif en_cadena:
            continue
        elif caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad -= 1
        elif caracter == "," and profundidad == 0:
            partes.append((contenido[inicio:indice], inicio))
            inicio = indice + 1
    partes.append((contenido[inicio:], inicio))
    return partes


# Lo que empieza otra sentencia. No se corta en SELECT (INSERT … SELECT es una sola), ni en SET o END (UPDATE … SET,
# CASE … END van dentro de la misma).
_INICIO_DE_SENTENCIA = re.compile(
    r";|(?<![\w@#$])(?:INSERT|UPDATE|DELETE|MERGE|CREATE|ALTER|DROP|TRUNCATE|DECLARE|WHILE|RETURN|EXEC(?:UTE)?)\b",
    re.IGNORECASE,
)
_TEMPORAL = re.compile(r"(?<![\w@#])([#@][A-Za-z_]\w*)")


def _temporales_relacionadas(limpio: str) -> set:
    """Pares {#A, #B} de temporales (o variables de tabla) que aparecen juntas en una misma sentencia."""
    pares = set()
    cortes = [0] + [m.start() for m in _INICIO_DE_SENTENCIA.finditer(limpio)] + [len(limpio)]
    for inicio, fin in zip(cortes, cortes[1:]):
        nombres = {n.lower() for n in _TEMPORAL.findall(limpio[inicio:fin])}
        pares |= {frozenset((a, b)) for a in nombres for b in nombres if a != b}
    return pares


def _validar_tipos_entre_temporales(texto: str, limpio: str) -> List[Hallazgo]:
    """
    Una misma columna declarada en varias tablas temporales (#T) o variables de
    tabla (@T) debe tener el mismo tipo y longitud: si una es VARCHAR(40) y la
    otra VARCHAR(30), al pasar los datos de una a otra se truncan o falla.
    """
    # Por columna: su nombre, cada tipo con las tablas que lo usan, y dónde aparece por primera vez.
    columnas: Dict[str, Dict] = {}
    patron = re.compile(
        r"\b(?:CREATE\s+TABLE\s+(#[A-Za-z_]\w*)|DECLARE\s+(@[A-Za-z_]\w*)\s+(?:AS\s+)?TABLE)\s*\(",
        re.IGNORECASE,
    )
    for match in patron.finditer(limpio):
        tabla = match.group(1) or match.group(2)
        apertura = match.end() - 1
        contenido = _contenido_entre_parentesis(limpio, apertura)
        for definicion, desplazamiento in _separar_por_comas(contenido):
            columna = re.match(
                rf"\s*({_IDENTIFICADOR})\s+([A-Za-z]+\s*(?:\(\s*(?:MAX|\d+)\s*(?:,\s*\d+\s*)?\))?)",
                definicion, re.IGNORECASE,
            )
            if not columna or columna.group(1).upper() in {"CONSTRAINT", "PRIMARY", "UNIQUE", "INDEX", "CHECK", "FOREIGN"}:
                continue
            nombre = columna.group(1).strip("[]")
            tipo = re.sub(r"\s+", "", columna.group(2)).upper()
            # Los ceros a la izquierda no cambian el tipo (usuaria, 17 nov.: VARCHAR(06) y VARCHAR(6) se marcaban
            # como distintos): se comparan los números, así VARCHAR(06) = VARCHAR(6) y DECIMAL(018,02) = DECIMAL(18,2).
            tipo = re.sub(r"\d+", lambda numero: str(int(numero.group())), tipo)
            posicion = apertura + 1 + desplazamiento + columna.start(1)
            datos = columnas.setdefault(nombre.lower(), {"nombre": nombre, "tipos": {}, "posicion": posicion,
                                                         "linea_de_tabla": {}, "posicion_de_tabla": {}})
            tablas = datos["tipos"].setdefault(tipo, [])
            if tabla.lower() not in (t.lower() for t in tablas):
                tablas.append(tabla)
                # Línea donde la temporal define la columna («Ir a la línea» del detalle).
                datos["linea_de_tabla"][(tipo, tabla.lower())] = _linea(texto, posicion)
                datos["posicion_de_tabla"][(tipo, tabla.lower())] = posicion

    # Solo cuentan las temporales que se relacionan (usuaria, 11 nov.: «c1» VARCHAR(2) en #TmpDetalle y
    # VARCHAR(MAX) en #TmpVss, que nunca se cruzan, no es un riesgo): una llena a la otra, se unen con JOIN o
    # se actualizan entre sí, es decir, aparecen en la misma sentencia.
    relacionadas = _temporales_relacionadas(limpio)
    for datos in columnas.values():
        if len(datos["tipos"]) < 2:
            continue
        cruzadas = {
            tabla.lower()
            for tipo, tablas in datos["tipos"].items() for tabla in tablas
            for otro_tipo, otras in datos["tipos"].items() if otro_tipo != tipo
            for otra in otras if frozenset((tabla.lower(), otra.lower())) in relacionadas
        }
        datos["tipos"] = {
            tipo: [t for t in tablas if t.lower() in cruzadas]
            for tipo, tablas in datos["tipos"].items()
            if any(t.lower() in cruzadas for t in tablas)
        }
        # La línea de la tarjeta es la primera de las tablas que se nombran, no la de una tabla descartada por no
        # cruzarse (usuaria, 8 dic., PRB05 PA_PagosTramas_Ins: decía L67 #MovimientoPago, que no estaba en el texto).
        posiciones = [datos["posicion_de_tabla"][(tipo, t.lower())]
                      for tipo, tablas in datos["tipos"].items() for t in tablas]
        if posiciones:
            datos["posicion"] = min(posiciones)

    # Todas las columnas en una sola observación, una viñeta corta por columna (texto de la usuaria, 7 nov.):
    # «'cCodAge': VARCHAR(3) en 8 tablas temporales y VARCHAR(5) en #FIN». Un tipo en una sola tabla lleva su
    # nombre; en varias, la cantidad («tablas temporales» solo la primera vez).
    distintas = [datos for datos in columnas.values() if len(datos["tipos"]) > 1]
    if not distintas:
        return []

    def enumerar(elementos: List[str]) -> str:
        return elementos[0] if len(elementos) == 1 else f"{', '.join(elementos[:-1])} y {elementos[-1]}"

    vinetas = []
    for datos in distintas:
        partes, con_sustantivo = [], False
        for tipo, tablas in datos["tipos"].items():
            if len(tablas) == 1:
                partes.append(f"{tipo} en {tablas[0]}")
            else:
                partes.append(f"{tipo} en {len(tablas)}" + ("" if con_sustantivo else " tablas temporales"))
                con_sustantivo = True
        vinetas.append(f"'{datos['nombre']}': {enumerar(partes)}")
    sujeto = "Se identificaron las siguientes columnas" if len(distintas) > 1 else "Se identificó la siguiente columna"
    hallazgo = _hallazgo(
        texto, distintas[0]["posicion"], "TIPO_DISTINTO_ENTRE_TEMPORALES",
        f"{sujeto} con diferentes tipos de datos o longitudes entre las tablas temporales: "
        f"{'; '.join(vinetas)}. Se recomienda validar los tipos de datos y longitudes definidos para cada columna, "
        f"ya que las diferencias pueden generar conversiones implícitas. De confirmarse que cumplen el mismo "
        f"propósito, se recomienda homologarlos.",
    )
    # «Ver en el código» recorre columna por columna, como en los JOIN: primero todas las temporales de esta
    # columna (tipo por tipo) y luego las de la siguiente; la barra dice el tipo de cada parada («etiquetas»).
    # «detalle» es la tabla de «Ver tablas» (Tipo de dato | Tablas temporales).
    hallazgo.grupos = []
    for datos in distintas:
        detalle = [
            {"tipo": tipo, "tablas": tablas,
             "lineas": [datos["linea_de_tabla"][(tipo, tabla.lower())] for tabla in tablas]}
            for tipo, tablas in datos["tipos"].items()
        ]
        hallazgo.grupos.append({
            "nombre": datos["nombre"],
            "tipo": "Columna",
            "lineas": [linea for fila in detalle for linea in fila["lineas"]],
            "etiquetas": [fila["tipo"] for fila in detalle for _ in fila["lineas"]],
            "detalle": detalle,
        })
    hallazgo.lineas = [n for grupo in hallazgo.grupos for n in grupo["lineas"]]
    return [hallazgo]


_COLLATE_EMPRESA = "SQL_Latin1_General_CP1_CI_AS"


def _validar_collate_openjson(texto: str, limpio: str) -> List[Hallazgo]:
    """COLLATE en las columnas del WITH de OPENJSON: sobra, toman el COLLATE de la base de datos."""
    return [
        _con_elemento(_hallazgo(texto, posicion, "OPENJSON_COLLATE_INNECESARIO", mensaje_collate_openjson(columnas)),
                      ", ".join(columnas))
        for posicion, columnas in collates_en_openjson(limpio)
    ]


def _validar_collate_usado(texto: str, limpio: str) -> List[Hallazgo]:
    """
    El COLLATE de la empresa es SQL_Latin1_General_CP1_CI_AS. DATABASE_DEFAULT
    depende de cada base (alto); otro COLLATE, como Modern_Spanish, se pide validar (medio).
    """
    hallazgos = []
    for match in re.finditer(r"\bCOLLATE\s+([A-Za-z_]\w*)", limpio, re.IGNORECASE):
        collate = match.group(1)
        if collate.upper() == _COLLATE_EMPRESA.upper():
            continue
        if dentro_de_openjson(limpio, match.start()):
            continue  # lo observa «COLLATE innecesario en OPENJSON»
        if collate.upper() == "DATABASE_DEFAULT":
            hallazgos.append(_con_elemento(_hallazgo(
                texto, match.start(1), "COLLATE_DATABASE_DEFAULT", MENSAJE_COLLATE_DATABASE_DEFAULT,
            ), "COLLATE DATABASE_DEFAULT"))
        else:
            hallazgos.append(_con_elemento(_hallazgo(
                texto, match.start(1), "COLLATE_DISTINTO_AL_ESTANDAR",
                f"Se identificó el COLLATE {collate}, distinto al que usa la empresa ({_COLLATE_EMPRESA}). "
                f"Valide si el COLLATE es el correcto, ya que si no coincide con el de las demás "
                f"tablas las comparaciones y los JOIN pueden fallar.",
            ), collate))
    return hallazgos


def _validar_collate_temporales(texto: str, limpio: str) -> List[Hallazgo]:
    """Toda columna de texto de una tabla temporal (#T) o variable de tabla (@T) lleva COLLATE.

    El mismo mensaje de siempre, agrupado por tabla (pedido de la usuaria, 7 nov.): una viñeta por tabla con
    todas sus columnas; «Ver en el código» recorre tabla por tabla, columna por columna.
    """
    agrupado = collate_agrupado(limpio, lambda posicion: _linea(texto, posicion), _tablas_para_descartar(limpio))
    if not agrupado:
        return []
    posicion, mensaje, grupos, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "TEMPORAL_TEXTO_SIN_COLLATE", mensaje)
    hallazgo.grupos, hallazgo.lineas = grupos, lineas
    return [hallazgo]


def _validar_select_estrella_en_exists(texto: str, limpio: str) -> List[Hallazgo]:
    """«Reemplazar SELECT * por SELECT 1» (bajo; usuaria, 7 dic.): todos los EXISTS (SELECT * …) en una observación."""
    casos = select_estrella_en_exists(limpio)
    if not casos:
        return []
    hallazgo = _hallazgo(texto, casos[0][0], REGLA_SELECT_EN_EXISTS,
                         mensaje_select_estrella_en_exists([(tabla, negado) for _, tabla, negado in casos]))
    lineas = sorted({_linea(texto, posicion) for posicion, _, _ in casos})
    if len(lineas) > 1:
        hallazgo.lineas = lineas
    return [hallazgo]


def _validar_comentarios(texto: str) -> List[Hallazgo]:
    """«Código comentado sin uso»: una sola observación con sus líneas y el texto de la usuaria (8 nov.)."""
    agrupado = codigo_comentado_agrupado(texto, lambda posicion: _linea(texto, posicion), bloque_con_if=True,
                                         opciones_set=True)
    if not agrupado:
        return []
    posicion, mensaje, lineas = agrupado
    hallazgo = _hallazgo(texto, posicion, "CODIGO_SQL_COMENTADO", mensaje)
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # «Ver en el código» recorre cada línea
    return [hallazgo]


def _validar_variables_de_tabla(texto: str, limpio: str) -> List[Hallazgo]:
    """Variables de tabla declaradas que no se leen en ninguna parte (usuaria, 8 nov.). Las que solo se declaran y las
    que se llenan pero no se leen van en observaciones separadas, cada una con su texto (13 nov.)."""
    descartes = _tablas_para_descartar(limpio)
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


# Acciones estándar del manual: la palabra completa se abrevia.
_ACCIONES_ABREVIADAS = {
    "consultar": "Sel", "consulta": "Sel", "select": "Sel", "seleccionar": "Sel",
    "actualizar": "Upd", "actualiza": "Upd", "update": "Upd",
    "insertar": "Ins", "inserta": "Ins", "insert": "Ins",
    "eliminar": "Del", "elimina": "Del", "delete": "Del", "borrar": "Del",
}
# Ejemplo fijo que usa el diccionario de procedimientos (diccionario_nomenclatura.py).
_EJEMPLO_NOMBRE = "PA_Cliente_Sel_PorDocumento"
_ACCIONES_ESTANDAR = {"sel": "Sel", "upd": "Upd", "ins": "Ins", "del": "Del"}
# Otras formas de nombrar la acción que solo se usan para armar el ejemplo.
_ACCIONES_EN_SUGERENCIA = {
    "get": "Sel", "obtener": "Sel", "listar": "Sel", "buscar": "Sel",
    "set": "Upd", "modificar": "Upd", "add": "Ins", "agregar": "Ins", "registrar": "Ins",
    "remove": "Del", "quitar": "Del",
}


def _nombre_sugerido(nombre: str) -> str:
    """
    Ejemplo de nombre correcto armado con el nombre escrito:
    PA_ConsultarVentas → PA_Ventas_Sel; Cliente_Upd_Estado → PA_Cliente_Upd_Estado.
    Si no se reconoce la acción se propone Sel; si no hay tabla, se indica "Tabla".
    """
    segmentos = [x for x in nombre.split("_") if x]
    # Prefijos de otros estándares (PA_, SP_, USP_) no forman parte del nombre sugerido.
    if segmentos and segmentos[0].upper() in {"PA", "SP", "USP", "PROC"}:
        segmentos = segmentos[1:]
    palabras = [p for segmento in segmentos for p in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", segmento)]
    accion, resto = None, []
    for palabra in palabras:
        abreviada = (_ACCIONES_ESTANDAR.get(palabra.lower()) or _ACCIONES_ABREVIADAS.get(palabra.lower())
                     or _ACCIONES_EN_SUGERENCIA.get(palabra.lower()))
        if abreviada and accion is None:
            accion = abreviada
        else:
            resto.append(_en_pascal(palabra))
    tabla = resto[0] if resto else "Tabla"
    finalidad = "".join(resto[1:])
    return "_".join(["PA", tabla, accion or "Sel"] + ([finalidad] if finalidad else []))


def _es_pascal(parte: str) -> bool:
    """PascalCase: mayúscula inicial (Cliente, TipoCambio). Las siglas (RRHH, BI) se revisan con el glosario."""
    return bool(re.fullmatch(r"(?:[A-Z][a-z0-9]+)+", parte)) or parte in {"Sel", "Upd", "Ins", "Del"}


def _en_pascal(parte: str) -> str:
    """CLIENTE o cliente → Cliente; TipoCambio se respeta."""
    if parte.isupper() or parte.islower():
        return parte.capitalize()
    return parte[0].upper() + parte[1:]


# Acción estándar pegada a la finalidad sin "_": SelEjecucionesDetalle, ConsultarDatos.
_ACCION_PEGADA = re.compile(
    r"(Sel|Upd|Ins|Del|Consultar|Actualizar|Insertar|Eliminar|Select|Update|Insert|Delete)([A-Z]\w*)$"
)
_ABREVIATURA_ACCION = {
    "sel": "Sel", "upd": "Upd", "ins": "Ins", "del": "Del",
    "consultar": "Sel", "select": "Sel", "actualizar": "Upd", "update": "Upd",
    "insertar": "Ins", "insert": "Ins", "eliminar": "Del", "delete": "Del",
}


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


def _validar_nombre_procedimiento(texto: str, limpio: str) -> List[Hallazgo]:
    """Nomenclatura: Esquema.PA_Tabla_Acción_Finalidad (en un ALTER solo el esquema)."""
    match = re.search(
        rf"\b(CREATE|ALTER)\s+(?:OR\s+ALTER\s+)?PROC(?:EDURE)?\s+"
        rf"({_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}})",
        limpio, re.IGNORECASE,
    )
    if not match:
        return []
    partes = [parte.strip().strip("[]") for parte in match.group(2).split(".")]
    nombre = partes[-1]
    posicion = match.start(2)
    hallazgos = []

    if len(partes) == 1:
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_SIN_ESQUEMA",
            # «Qué hacer»: texto de la usuaria (7 nov.), igual en Reportes.
            f"El procedimiento {nombre} no tiene declarado un esquema. Se recomienda indicar el esquema correspondiente; de ser dbo, colocarlo "
            f"explícitamente (ej.: dbo.{nombre}), ya que, si se omite, se utiliza el esquema predeterminado del "
            f"usuario, lo que podría ocasionar que el objeto se cree o modifique en un esquema distinto al esperado.",
        ))

    # En un ALTER el procedimiento ya existe: su nombre no se puede cambiar.
    if match.group(1).upper() != "CREATE":
        return hallazgos

    segmentos = nombre.split("_")
    if segmentos[0].upper() != "PA":
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_SIN_PREFIJO_PA",
            f"Se identificó que el procedimiento {nombre} no empieza con el prefijo PA_. Se recomienda usar el "
            f"formato PA_Tabla_Acción_Finalidad, ya que PA identifica a los procedimientos almacenados "
            f"(ej.: {_nombre_sugerido(nombre)}).",
        ))
        return hallazgos
    # PA_ y pa_ son equivalentes: el prefijo no distingue mayúsculas.

    if len(segmentos) < 3 or not all(segmentos[1:3]):
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_NOMBRE_INCOMPLETO",
            f"Se identificó que el nombre del procedimiento {nombre} no indica la tabla y la acción. Se "
            f"recomienda usar el formato PA_Tabla_Acción_Finalidad, ya que así se entiende qué hace el "
            f"procedimiento (ej.: {_nombre_sugerido(nombre)}).",
        ))
        return hallazgos

    pegada = _hallazgo_accion_pegada(texto, posicion, nombre, segmentos)
    if pegada:
        hallazgos.append(pegada)
        return hallazgos

    tabla, accion, finalidad = segmentos[1], segmentos[2], [parte for parte in segmentos[3:] if parte]
    abreviatura = _ACCIONES_ABREVIADAS.get(accion.lower())
    es_estandar = accion.lower() in {"sel", "upd", "ins", "del"}
    es_verbo = bool(re.fullmatch(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]+(?:ar|er|ir)", accion, re.IGNORECASE))

    if abreviatura and accion != abreviatura:
        sugerido = "_".join(["PA", _en_pascal(tabla), abreviatura] + [_en_pascal(x) for x in finalidad])
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_ACCION_NO_ABREVIADA",
            f"La acción del procedimiento {nombre} está escrita como '{accion}'. "
            f"Usar la abreviatura del manual, {abreviatura}, ya que así se nombran las acciones "
            f"estándar (ej.: {sugerido}).",
        ))
    elif not es_estandar and not es_verbo:
        sugerido = "_".join(["PA", _en_pascal(tabla), "Sel", _en_pascal(accion)] + [_en_pascal(x) for x in finalidad])
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_SIN_ACCION",
            f"Se identificó que el nombre del procedimiento {nombre} no indica una acción: '{accion}' no es "
            f"Sel, Upd, Ins, Del ni un verbo. Se recomienda añadir la acción después de la tabla, ya que así se "
            f"entiende qué hace el procedimiento (ej.: {sugerido}).",
        ))
        accion = None  # su mayúscula ya se corrige en la sugerencia anterior

    # La finalidad es opcional según el manual (Dbo.PA_Persona_Sel es válido), pero se recomienda (usuaria, 24 nov.).
    # Si la acción no se reconoció, el tercer tramo ya se trata como finalidad en la observación de «sin acción».
    if not finalidad and accion is not None:
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_SIN_FINALIDAD",
            f"Se identificó que el nombre del procedimiento {nombre} no indica su finalidad. Se recomienda "
            f"evaluar añadirla después de la acción (ej.: PA_Cliente_Sel_PorDocumento), ya que permite identificar con más "
            f"claridad el propósito del procedimiento.",
        ))

    partes = [tabla] + ([accion] if accion and not abreviatura else []) + finalidad
    fuera_de_estandar = [parte for parte in partes if not _es_pascal(parte)]
    # Una sigla pegada a otras palabras (SaldoRenovacionPF) no es un error seguro: se pide validarla.
    # Según el glosario: aprobadas ([]) no se marcan; desconocidas se piden validar; None = error real.
    siglas = {parte: _revisar_siglas(parte, _PASCAL_CASE) for parte in fuera_de_estandar}
    con_sigla = [s for parte in fuera_de_estandar for s in (siglas[parte] or [])]
    errores = [parte for parte in fuera_de_estandar if siglas[parte] is None]
    if con_sigla:
        observacion_sigla = _hallazgo(
            texto, posicion, "PROCEDIMIENTO_NOMBRE_CON_SIGLA",
            f"Se identificó que el nombre del procedimiento {nombre} contiene "
            f"{_texto_siglas(list(dict.fromkeys(con_sigla)))}. Validar que "
            f"{'la sigla sea comprensible y esté estandarizada' if len(set(con_sigla)) == 1 else 'las siglas sean comprensibles y estén estandarizadas'}. "
            f"De ser necesario, reemplazar{'la' if len(set(con_sigla)) == 1 else 'las'} por términos descriptivos "
            f"que faciliten la comprensión del nombre del procedimiento.",
        )
        observacion_sigla.siglas = list(dict.fromkeys(con_sigla))
        hallazgos.append(observacion_sigla)
    if errores:
        # Solo se sugiere un nombre si es distinto y correcto; si no, se indica la parte sin inventar.
        casos = []
        for parte in errores:
            sugerida = _a_pascal_case(parte)
            casos.append(f"{parte} → {sugerida}" if sugerida and sugerida != parte and _es_pascal(sugerida) else parte)
        hallazgos.append(_hallazgo(
            texto, posicion, "PROCEDIMIENTO_NOMBRE_NO_PASCALCASE",
            f"Se verificó que partes del nombre {nombre} no están en PascalCase ({', '.join(casos)}). Se "
            f"recomienda escribir cada palabra con mayúscula inicial y el resto en minúscula, ya que es el "
            f"estándar de nomenclatura.",
        ))
    return hallazgos


def _con_elemento(hallazgo: Hallazgo, elemento: str, detalle: Optional[str] = None) -> Hallazgo:
    """Lo que se nombra en la observación (y su detalle) para agruparla sin repetir la frase."""
    hallazgo.elemento, hallazgo.detalle = elemento, detalle
    return hallazgo


def _con_elemento_al_final(elemento: str, hallazgo: Hallazgo) -> Hallazgo:
    """Como _con_elemento, con el elemento primero (cuando el hallazgo se arma en varias líneas)."""
    return _con_elemento(hallazgo, elemento)


def _accion_nolock(grupo: List[Hallazgo]) -> str:
    """«actualización», «eliminación» o, si el grupo tiene de las dos, «modificación» (NOLOCK_EN_TABLA_FISICA)."""
    acciones = {getattr(h, "accion", "actualización") for h in grupo}
    return next(iter(acciones)) if len(acciones) == 1 else "modificación"


def _sin_where_que_hacer(grupo: List[Hallazgo]) -> str:
    acciones = {getattr(h, "detalle", "") for h in grupo}
    verbo = "actualizar" if acciones == {"UPDATE"} else "eliminar" if acciones == {"DELETE"} else "modificar"
    return (f"Se recomienda agregar la condición WHERE que limite los registros a {verbo}, ya que sin ella el cambio "
            f"afecta a toda la tabla.")


# Varias observaciones de una regla en una sola, sin repetir la frase (usuaria, 21 nov.): 2 casos en el párrafo,
# 3 en viñetas, más de 3 en tabla; lo mismo repetido, una sola frase.
_AGRUPADAS = {
    "NOLOCK_EN_TABLA_TEMPORAL": Plantilla(
        parrafo="Se identificó el uso de WITH (NOLOCK) en las tablas temporales {casos}.",
        lista="Se identificó el uso de WITH (NOLOCK) en las siguientes tablas temporales",
        que_hacer=accion_del_primero,
        fila="Tabla temporal",
    ),
    "HINT_BLOQUEO_PROHIBIDO": Plantilla(
        parrafo="Se detectó el uso de {casos}.",
        lista="Se detectó el uso de las siguientes sugerencias de bloqueo",
        que_hacer="Se recomienda retirarlas y dejar que el motor gestione los bloqueos, ya que forzarlo no está "
                  "permitido por las buenas prácticas y detiene a los demás procesos que usan la tabla.",
        fila="Sugerencia",
        columna="Qué hace",
        columna_en_texto=True,
    ),
    "HINT_PLAN_PROHIBIDO": Plantilla(
        parrafo="Se verificó el uso de {casos}, que le indican al motor de base de datos cómo ejecutar la consulta.",
        lista="Se verificó el uso de las siguientes sugerencias que le indican al motor de base de datos cómo "
              "ejecutar la consulta",
        que_hacer="Retirarlas, ya que no está permitido forzar al motor y es el optimizador quien decide el mejor "
                  "plan de ejecución.",
        fila="Sugerencia",
    ),
    "CATALOGO_SISTEMA_PROHIBIDO": Plantilla(
        parrafo="Se detectaron consultas a {casos}, tablas internas de SQL Server.",
        lista="Se detectaron consultas a las siguientes tablas internas de SQL Server",
        que_hacer=accion_del_primero,
        fila="Tabla interna",
    ),
    "CAST_EN_JOIN_PROHIBIDO": Plantilla(
        parrafo="Se identificaron conversiones en la condición del JOIN con las tablas {casos}.",
        lista="Se identificaron conversiones en la condición del JOIN con las siguientes tablas",
        que_hacer=accion_del_primero,
        fila="Tabla",
        columna="Conversión",
    ),
    "MODIFICACION_SIN_WHERE": Plantilla(
        parrafo="Se identificaron modificaciones sin condición WHERE sobre las tablas {casos}, que afectarán todos "
                "sus registros.",
        lista="Se identificaron las siguientes modificaciones sin condición WHERE, que afectarán todos los registros "
              "de la tabla",
        uno="Se identificaron modificaciones sin condición WHERE sobre la tabla {casos}, que afectarán todos sus "
            "registros.",
        que_hacer=_sin_where_que_hacer,
        fila="Tabla",
        columna="Operación",
    ),
    "ESQUEMA_OMITIDO_ENTRE_BASES": PLANTILLA_ESQUEMA_ENTRE_BASES,
    "WHILE_PROHIBIDO": Plantilla(
        repetido="Se identificó el uso de bucles WHILE en el procedimiento.",
        que_hacer=accion_del_primero,
    ),
    "ORDER_BY_NUMERICO_PROHIBIDO": Plantilla(
        repetido="Se encontraron ORDER BY por posición de columna (ORDER BY con números).",
        que_hacer=accion_del_primero,
    ),
    "REPLACE_ANIDADO_TRANSLATE": Plantilla(
        repetido="Se identificaron REPLACE anidados que pueden reemplazarse por TRANSLATE.",
        que_hacer=accion_del_primero,
    ),
    "COLLATE_DATABASE_DEFAULT": PLANTILLA_COLLATE_DATABASE_DEFAULT,
    # Sin repetir «se identificó que la tabla … se crea con SELECT INTO» en cada caso (usuaria, 22 nov.).
    "SELECT_INTO_PROHIBIDO": Plantilla(
        parrafo="Se identificó que las tablas {casos} se crean con SELECT INTO.",
        lista="Se identificaron las siguientes tablas creadas con SELECT INTO",
        que_hacer=accion_del_primero,
        fila="Tabla",
    ),
    # Textos agrupados sin repetir la frase en cada caso (usuaria, 22 nov.: «que ni una regla muestre el mensaje
    # antiguo»). 2 casos en el párrafo, 3 en viñetas y más de 3 en tabla.
    "GOTO_PROHIBIDO": Plantilla(
        parrafo="Se identificaron instrucciones GOTO hacia las etiquetas {casos}.",
        lista="Se identificaron instrucciones GOTO hacia las siguientes etiquetas",
        que_hacer=accion_del_primero,
        fila="Etiqueta",
    ),
    "MERGE_PROHIBIDO": Plantilla(
        parrafo="Se detectaron sentencias MERGE sobre las tablas {casos}.",
        lista="Se detectaron sentencias MERGE sobre las siguientes tablas",
        que_hacer=accion_del_primero,
        fila="Tabla",
    ),
    "NOLOCK_EN_TABLA_FISICA": Plantilla(
        parrafo=lambda grupo: "Se identificó el uso de WITH (NOLOCK) en las tablas {casos}, sobre las cuales se "
                              f"realiza una {_accion_nolock(grupo)}.",
        lista=lambda grupo: "Se identificó el uso de WITH (NOLOCK) en las siguientes tablas, sobre las cuales se "
                            f"realiza una {_accion_nolock(grupo)}",
        que_hacer=accion_del_primero,
        fila="Tabla",
    ),
    "NOLOCK_EN_SUBCONSULTA_DE_UPDATE": Plantilla(
        parrafo="Se identificó el uso de WITH (NOLOCK) en las subconsultas que seleccionan el registro a actualizar "
                "en las tablas {casos}.",
        lista="Se identificó el uso de WITH (NOLOCK) en las subconsultas que seleccionan el registro a actualizar "
              "en las siguientes tablas",
        que_hacer=accion_del_primero,
        fila="Tabla",
    ),
    "COLLATE_EN_PREDICADO": Plantilla(
        parrafo="Se detectaron COLLATE en las condiciones sobre {casos}.",
        lista="Se detectaron COLLATE en las condiciones sobre las siguientes columnas",
        # Todas en el mismo tipo de condición: se dice una vez («del WHERE»), no «(WHERE)» en cada columna.
        detalle_comun=True,
        parrafo_comun="Se detectaron COLLATE en la condición del {detalle} sobre {casos}.",
        lista_comun="Se detectaron COLLATE en la condición del {detalle} sobre las siguientes columnas",
        que_hacer=accion_del_primero,
        fila="Columna",
        columna="Condición",
    ),
    "STUFF_FOR_XML_PATH_PROHIBIDO": Plantilla(
        parrafo="Se identificaron concatenaciones con STUFF y FOR XML PATH sobre las tablas {casos}.",
        lista="Se identificaron concatenaciones con STUFF y FOR XML PATH sobre las siguientes tablas",
        que_hacer=accion_del_primero,
        fila="Tabla",
    ),
    "FN_SPLIT_PROHIBIDO": Plantilla(
        parrafo="Se verificó el uso de la función dbo.FN_SPLIT para dividir {casos}.",
        lista="Se verificó el uso de la función dbo.FN_SPLIT para dividir los siguientes datos",
        que_hacer=accion_del_primero,
        fila="Dato",
    ),
    "LTRIM_RTRIM_PROHIBIDO": Plantilla(
        parrafo="Se identificó la combinación de LTRIM y RTRIM sobre {casos} para quitar espacios.",
        lista="Se identificó la combinación de LTRIM y RTRIM para quitar espacios sobre los siguientes datos",
        que_hacer=accion_del_primero,
        fila="Dato",
    ),
    "OPENJSON_COLLATE_INNECESARIO": Plantilla(
        parrafo="Se identificó el uso de COLLATE en las columnas {casos} de los bloques OPENJSON.",
        lista="Se identificó el uso de COLLATE en las siguientes columnas de los bloques OPENJSON",
        que_hacer=accion_del_primero,
        fila="Columnas",
    ),
    "WAITFOR_DELAY_PROHIBIDO": Plantilla(
        parrafo="Se identificó el uso de {casos}, que detienen la ejecución del procedimiento.",
        lista="Se identificó el uso de las siguientes esperas, que detienen la ejecución del procedimiento",
        que_hacer=accion_del_primero,
        fila="Espera",
    ),
    "SQL_DINAMICO_PROHIBIDO": Plantilla(
        parrafo="Se identificó SQL dinámico: las consultas guardadas en {casos} se arman como texto y se ejecutan "
                "con EXEC o sp_executesql.",
        lista="Se identificó SQL dinámico en las consultas guardadas en las siguientes variables",
        que_hacer=accion_del_primero,
        fila="Variable",
    ),
    "LEFT_REEMPLAZABLE_POR_LIKE": Plantilla(
        parrafo="Se identificó el uso de {casos} en condiciones.",
        lista="Se identificó el uso de las siguientes condiciones",
        que_hacer=accion_del_primero,
        fila="Condición",
    ),
    "DOCUMENTO_GUARDADO_EN_BD": Plantilla(
        parrafo="Se identificó que el procedimiento guarda documentos en la base de datos: {casos}.",
        lista="Se identificó que el procedimiento guarda documentos en la base de datos en los siguientes casos",
        que_hacer=accion_del_primero,
        fila="Caso",
    ),
    "COLLATE_DISTINTO_AL_ESTANDAR": Plantilla(
        parrafo=f"Se identificaron los COLLATE {{casos}}, distintos al que usa la empresa ({_COLLATE_EMPRESA}).",
        lista=f"Se identificaron los siguientes COLLATE distintos al que usa la empresa ({_COLLATE_EMPRESA})",
        que_hacer=accion_del_primero,
        fila="COLLATE",
    ),
}


def _agrupar_repetidos(hallazgos: List[Hallazgo]) -> List[Hallazgo]:
    """Une los hallazgos de una misma regla en uno solo, con todas sus líneas.

    Formato: "Se encontraron N observaciones de este tipo: hecho uno; hecho dos.
    Acción." Las líneas van solo arriba de la observación, no en el texto (usuaria, 21 nov.).
    """
    grupos: Dict[str, List[Hallazgo]] = {}
    for hallazgo in hallazgos:
        grupos.setdefault(hallazgo.regla, []).append(hallazgo)

    resumidos: List[Hallazgo] = []
    for regla, grupo in grupos.items():
        if len(grupo) == 1:
            resumidos.append(grupo[0])
            continue
        if regla in _AGRUPADAS:
            resumidos.append(agrupar_casos(grupo, _AGRUPADAS[regla]))
            continue
        numeros = sorted({hallazgo.linea for hallazgo in grupo})
        if len({h.mensaje for h in grupo}) == 1:
            # Lo mismo en varias líneas (sp_send_dbmail dos veces): su mensaje una vez; las líneas van arriba de la
            # observación (usuaria, 22 nov.: sin «Se encontraron 2 observaciones de este tipo»).
            unico = grupo[0]
            unico.linea, unico.lineas = numeros[0], numeros
            resumidos.append(unico)
            continue
        partes = [re.split(r"(?<=[.?])\s+(?=[A-ZÁÉÍÓÚÑ¿(])", h.mensaje, maxsplit=1) for h in grupo]
        if all(len(parte) == 2 for parte in partes):
            hechos = list(dict.fromkeys(parte[0][:1].lower() + parte[0][1:].rstrip(".") for parte in partes))
            detalle = "; ".join(hechos) + ". " + partes[0][1]
        else:
            detalle = " ".join(dict.fromkeys(h.mensaje for h in grupo))
        resumen = Hallazgo(
            linea=numeros[0],
            origen=grupo[0].origen,
            severidad=grupo[0].severidad,
            regla=regla,
            mensaje=f"Se encontraron {len(grupo)} observaciones de este tipo: {detalle}",
        )
        resumen.lineas = numeros  # para recorrer los casos uno a uno desde «Ver en el código»
        resumidos.append(resumen)
    return resumidos


# Uso de JSON o XML: el único caso en que se permite VARCHAR(MAX).
_USO_JSON_XML = re.compile(
    r"\bFOR\s+(?:JSON|XML)\b|\bOPENJSON\s*\(|\bJSON_(?:VALUE|QUERY|MODIFY)\s*\(|\bISJSON\s*\(|"
    r"\bOPENXML\s*\(|\bAS\s+XML\b|\bCONVERT\s*\(\s*XML\b|\.(?:value|nodes|query|exist)\s*\(",
    re.IGNORECASE,
)


def _sentencia_de(limpio: str, posicion: int) -> str:
    inicio = limpio.rfind(";", 0, posicion) + 1
    fin = limpio.find(";", posicion)
    return limpio[inicio:fin if fin >= 0 else len(limpio)]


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
    """VARCHAR(MAX) solo se permite para JSON, XML, listas para STRING_SPLIT o datos de una tabla heredada."""
    hallazgos = []
    casos = []  # (posición, variable o None, tipo)
    # Una variable que no se usa ya sale en «Variable sin uso»: se elimina y no hace falta cambiarle el tamaño
    # (usuaria, 21 nov.: @cMensajeError salía dos veces).
    sin_uso = {variable.lower() for variable, _ in variables_sin_uso(limpio)}
    descartes = _tablas_para_descartar(limpio)
    for match in re.finditer(r"\bN?VARCHAR\s*\(\s*MAX\s*\)", limpio, re.IGNORECASE):
        declarado = re.search(r"(@?[A-Za-z_]\w*)\s+(AS\s+)?$", limpio[:match.start()])
        nombre = declarado.group(1) if declarado and declarado.group(1).upper() not in {"AS", "CAST", "CONVERT"} else None
        if nombre and nombre.lower() in sin_uso:
            continue
        # Columna de una @T que solo descarta el resultado de un EXEC: nunca se lee (usuaria, 7 dic.).
        if en_tabla_para_descartar(limpio, match.start(), descartes):
            continue
        # «CAST(a AS VARCHAR(MAX))» es una conversión, no la declaración de «a» (con AS solo se declaran variables).
        conversion = bool(nombre and declarado.group(2) and not nombre.startswith("@"))
        if nombre and not conversion:
            usos = re.finditer(rf"(?<![\w@]){re.escape(nombre)}\b", limpio, re.IGNORECASE)
            # Un HTML (cuerpo de un correo, una tabla) también puede ser largo: se justifica igual.
            es_json_xml = re.search(r"json|xml", nombre, re.IGNORECASE) or nombre_de_html(nombre) or prefijo_json(nombre) or (
                nombre.startswith("@") and _va_a_columna_json(limpio, nombre)) or any(
                _USO_JSON_XML.search(_sentencia_varchar(limpio, uso.start())) or arma_html(texto, limpio, uso.start())
                for uso in usos
            )
            # Una lista que se separa con STRING_SPLIT (ej.: '205,307,312,...') puede ser larga: ahí se justifica.
            es_lista = re.search(rf"\bSTRING_SPLIT\s*\(\s*{re.escape(nombre)}\b", limpio, re.IGNORECASE)
        else:
            nombre = None
            es_json_xml = (_USO_JSON_XML.search(_sentencia_varchar(limpio, match.start()))
                           or arma_html(texto, limpio, match.start())
                           or convierte_xml_json_html(limpio, match.start()))
            es_lista = None
        if es_json_xml or es_lista:
            continue
        casos.append((match.start(), nombre, re.sub(r"\s+", "", match.group(0)).upper()))
    if not casos:
        return hallazgos
    # Todos los casos en una sola observación, sin redundar (usuaria, 18 nov.): cada variable se nombra una vez.
    tipos = list(dict.fromkeys(tipo for _, _, tipo in casos))
    tipo = " o ".join(tipos)
    nombres = list(dict.fromkeys(nombre for _, nombre, _ in casos if nombre))
    def enumerar(elementos: List[str]) -> str:
        return elementos[0] if len(elementos) == 1 else f"{', '.join(elementos[:-1])} y {elementos[-1]}"

    if len(casos) == 1:
        problema = (f"Se detectó que {nombres[0]} se declara como {tipo} y no guarda JSON, XML ni HTML." if nombres
                    else f"Se detectó el uso de {tipo} y no guarda JSON, XML ni HTML.")
    elif len(nombres) == len(casos):
        problema = f"Se detectó que {enumerar(nombres)} se declaran como {tipo} y no guardan JSON, XML ni HTML."
    elif nombres:
        variables = "la variable" if len(nombres) == 1 else "las variables"
        problema = (f"Se detectaron {len(casos)} usos de {tipo} que no guardan JSON, XML ni HTML, entre ellos "
                    f"{variables} {enumerar(nombres)}.")
    else:
        problema = f"Se detectaron {len(casos)} usos de {tipo} que no guardan JSON, XML ni HTML."
    hallazgo = _hallazgo(
        texto, casos[0][0], "VARCHAR_MAX_PROHIBIDO",
        # «Qué hacer» con el texto de la usuaria (2 nov.).
        f"{problema} Evitar el uso de {tipos[0]}, salvo para tipos de datos JSON, XML, HTML o tablas heredadas. En "
        f"los demás casos, definir una longitud adecuada al contenido que se almacenará "
        f"(ej.: {tipos[0].replace('MAX', '500')}).",
    )
    lineas = sorted({_linea(texto, posicion) for posicion, _, _ in casos})
    if len(lineas) > 1:
        hallazgo.lineas = lineas  # arriba en la tarjeta; se recorren con «Ver en el código»
    hallazgos.append(hallazgo)
    return hallazgos


def _validar_waitfor(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for match in re.finditer(r"\bWAITFOR\s+(DELAY|TIME)\s*('[^']*')?", limpio, re.IGNORECASE):
        tipo = match.group(1).upper()
        valor = match.group(2) or ""
        espera = f" {valor}" if valor else ""
        if tipo == "DELAY" and _duracion_en_palabras(valor):
            efecto = f"que detiene la ejecución del procedimiento durante {_duracion_en_palabras(valor)}"
        elif tipo == "TIME" and valor:
            efecto = f"que detiene la ejecución del procedimiento hasta las {valor.strip(chr(39))}"
        else:
            efecto = "que detiene la ejecución del procedimiento"
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "WAITFOR_DELAY_PROHIBIDO",
            f"Se identificó el uso de WAITFOR {tipo}{espera}, {efecto}. Se recomienda retirar esta instrucción, "
            f"ya que obligar al motor de base de datos a esperar innecesariamente retrasa la ejecución y "
            f"constituye una mala práctica.",
        ), f"WAITFOR {tipo}{espera}"))
    return hallazgos


_NUMEROS = (
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis "
    "diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco "
    "veintiséis veintisiete veintiocho veintinueve"
).split()
_DECENAS = {3: "treinta", 4: "cuarenta", 5: "cincuenta"}


def _numero_en_palabras(numero: int, femenino: bool = False) -> str:
    if numero < 30:
        palabra = _NUMEROS[numero]
    else:
        decena, unidad = divmod(numero, 10)
        palabra = _DECENAS.get(decena, str(numero)) + (f" y {_NUMEROS[unidad]}" if unidad else "")
    if numero % 10 == 1 and numero != 11:
        palabra = palabra[:-3] + ("una" if femenino else "un")  # uno -> un / una; veintiuno -> veintiún
        palabra = palabra.replace("veintiun", "veintiún")
    return palabra


def _duracion_en_palabras(valor: str) -> str:
    """'00:00:05' -> 'cinco segundos'; '00:01:30' -> 'un minuto y treinta segundos'."""
    partes = re.fullmatch(r"'(\d{1,2}):(\d{1,2})(?::(\d{1,2}))?(?:\.\d+)?'", valor.strip())
    if not partes:
        return ""
    horas, minutos, segundos = (int(p) if p else 0 for p in partes.groups())
    trozos = []
    for cantidad, singular, plural, femenino in (
        (horas, "hora", "horas", True), (minutos, "minuto", "minutos", False), (segundos, "segundo", "segundos", False),
    ):
        if cantidad:
            trozos.append(f"{_numero_en_palabras(cantidad, femenino)} {singular if cantidad == 1 else plural}")
    if not trozos:
        return ""
    return trozos[0] if len(trozos) == 1 else f"{', '.join(trozos[:-1])} y {trozos[-1]}"


def _validar_raiserror(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for match in re.finditer(r"\bRAISERROR\b", limpio, re.IGNORECASE):
        if _raiserror_informativo(limpio, match.end()):
            continue
        hallazgos.append(_hallazgo(
            texto, match.start(), "RAISERROR_USAR_THROW",
            # Texto de la usuaria.
            "Se identificó el uso de RAISERROR para mostrar errores. Se recomienda reemplazar el uso de RAISERROR "
            "por THROW, ya que es una alternativa más moderna para el manejo de errores en SQL Server y permite "
            "conservar la información original del error.",
        ))
    return hallazgos


def _validar_in_un_valor(texto: str, limpio: str, con_textos: str) -> List[Hallazgo]:
    """IN se usa con dos o más valores; con uno solo corresponde = (o <> si es NOT IN)."""
    hallazgos = []
    casos = []  # (posición, operador, columna, valor)
    # LEFT(col, 1) IN ('A') ya se observa como LIKE (que reemplaza también al IN): no se repite.
    con_like = {posicion for posicion, _ in left_reemplazable_por_like(con_textos)}
    patron = re.compile(r"\b(NOT\s+)?IN\s*\(\s*([^,()]+?)\s*\)", re.IGNORECASE)
    for match in patron.finditer(limpio):
        # Lo que se compara: una columna (c.cEstado) o una función (UPPER(cRhCod)).
        expresion = expresion_antes(limpio, match.start())
        if not expresion or expresion[0] in con_like:
            continue
        columna, negado = texto[expresion[0]:expresion[0] + len(expresion[1])], bool(match.group(1))
        columna = re.sub(r"\s+", " ", columna)
        # El valor se toma del código original: en "limpio" el contenido de los textos va en blanco.
        valor = texto[match.start(2):match.end(2)]
        if re.match(r"SELECT\b", valor, re.IGNORECASE):
            continue  # IN (SELECT ...) es una subconsulta, no una lista de valores
        casos.append((expresion[0], "NOT IN" if negado else "IN", columna, valor))
    if not casos:
        return []
    # Todos los casos en una sola observación, sin redundar (usuaria, 18 nov.): cada uno se nombra una vez y el
    # «Qué hacer» dice el reemplazo de cada operador (IN por =, NOT IN por <>), no solo el del primero.
    reemplazo = {"IN": "=", "NOT IN": "<>"}
    distintos = list(dict.fromkeys((op, col, val) for _, op, col, val in casos))
    operadores = list(dict.fromkeys(op for op, _, _ in distintos))
    ejemplos = list(dict.fromkeys(f"{col} {reemplazo[op]} {val}" for op, col, val in distintos))
    if len(casos) == 1:
        _, op, col, val = casos[0]
        mensaje = (f"Se identificó el uso del operador {op} para comparar un único valor en {col} {op} ({val}). "
                   f"Se recomienda reemplazar {op} por {reemplazo[op]}, ya que se está comparando un solo valor. "
                   f"El operador {op} es más apropiado para comparar múltiples valores (ej.: {col} {reemplazo[op]} "
                   f"{val}).")
    else:
        lista = " y ".join(f"{col} {op} ({val})" for op, col, val in distintos) if len(distintos) <= 2 else (
            ", ".join(f"{col} {op} ({val})" for op, col, val in distintos[:-1])
            + f" y {distintos[-1][1]} {distintos[-1][0]} ({distintos[-1][2]})")
        if len(operadores) == 1:
            op = operadores[0]
            mensaje = (f"Se identificaron {len(casos)} casos del uso del operador {op} para comparar un único valor "
                       f"en {lista}. Se recomienda reemplazar {op} por {reemplazo[op]}, ya que se está comparando un "
                       f"solo valor. El operador {op} es más apropiado para comparar múltiples valores (ej.: "
                       f"{ejemplos[0]}).")
        else:
            mensaje = (f"Se identificaron {len(casos)} casos del uso de los operadores IN y NOT IN para comparar un "
                       f"único valor en {lista}. Se recomienda reemplazar IN por = y NOT IN por <>, ya que se está "
                       f"comparando un solo valor. Estos operadores son más apropiados para comparar múltiples "
                       f"valores (ej.: {' y '.join(ejemplos[:2])}).")
    # Varios casos van en tabla (usuaria, 8 dic.: «mira que dijimos y sigue saliendo», PRB04 con 29 casos en un
    # párrafo): una fila por columna y operador, con sus valores y líneas. Sin número en el texto: la etiqueta de la
    # tarjeta cuenta las filas (antes decía «29 casos» y la etiqueta «25 casos»).
    filas = _filas_in_un_valor(texto, casos, reemplazo)
    if len(distintos) > 1 and len(filas) > 1:
        if len(operadores) == 1:
            op = operadores[0]
            mensaje = (f"Se identificó el uso del operador {op} para comparar un único valor en las siguientes "
                       f"columnas. Se recomienda reemplazar {op} por {reemplazo[op]}, ya que se está comparando un "
                       f"solo valor. El operador {op} es más apropiado para comparar múltiples valores (ej.: "
                       f"{ejemplos[0]}).")
        else:
            mensaje = (f"Se identificó el uso de los operadores IN y NOT IN para comparar un único valor en las "
                       f"siguientes columnas. Se recomienda reemplazar IN por = y NOT IN por <>, ya que se está "
                       f"comparando un solo valor. Estos operadores son más apropiados para comparar múltiples "
                       f"valores (ej.: {' y '.join(ejemplos[:2])}).")
    hallazgo = _hallazgo(texto, casos[0][0], "IN_CON_UN_SOLO_VALOR", mensaje)
    if len(distintos) > 1 and len(filas) > 1:
        hallazgo.grupos = filas  # tabla Columna | Cambiar | Valores
        hallazgo.lineas = [n for fila in filas for n in fila["lineas"]]
    else:
        lineas = sorted({_linea(texto, posicion) for posicion, _, _, _ in casos})
        if len(lineas) > 1:
            hallazgo.lineas = lineas  # arriba en la tarjeta; se recorren con «Ver en el código»
    hallazgos.append(hallazgo)
    return hallazgos


def _filas_in_un_valor(texto: str, casos, reemplazo) -> List[Dict]:
    """Una fila por columna y operador (en el orden en que aparecen), con sus valores y líneas, para la tabla."""
    filas: Dict[Tuple[str, str], Dict] = {}
    for posicion, op, columna, valor in sorted(casos):
        fila = filas.setdefault((columna.lower(), op), {
            "nombre": columna, "tipo": "Columna", "operador": op, "cambiarPor": reemplazo[op],
            "valores": [], "lineas": []})
        if valor not in fila["valores"]:
            fila["valores"].append(valor)
        fila["lineas"].append(_linea(texto, posicion))
    # El recorrido de «Ver en el código» necesita nombres únicos: la misma columna con IN y con NOT IN se distingue.
    columnas = [fila["nombre"].lower() for fila in filas.values()]
    for fila in filas.values():
        if columnas.count(fila["nombre"].lower()) > 1:
            fila["nombre"] = f"{fila['nombre']} {fila['operador']}"
    return list(filas.values())


def _validar_left_como_like(texto: str, limpio: str) -> List[Hallazgo]:
    """LEFT(col, n) = 'abc' en un filtro: con LIKE 'abc%' se aprovechan los índices (ver left_like)."""
    return [
        _con_elemento(_hallazgo(texto, posicion, "LEFT_REEMPLAZABLE_POR_LIKE", mensaje), condicion_de_left(mensaje))
        for posicion, mensaje in left_reemplazable_por_like(limpio)
    ]


def _desarmar_replace(expresion: str):
    """REPLACE(REPLACE(x, 'a', '1'), 'b', '2') → (x, [('a', '1'), ('b', '2')]) o None."""
    pares = []
    actual = expresion.strip()
    while True:
        cabecera = re.match(r"REPLACE\s*\(", actual, re.IGNORECASE)
        if not cabecera or not actual.endswith(")"):
            break
        argumentos = [parte.strip() for parte, _ in _separar_por_comas(actual[cabecera.end():-1])]
        if len(argumentos) != 3:
            return None
        actual = argumentos[0]
        pares.insert(0, (argumentos[1], argumentos[2]))
    return actual, pares


_UN_CARACTER_LITERAL = re.compile(r"(N?)'([^']|'')'", re.IGNORECASE)
_UN_CARACTER_CHAR = re.compile(r"N?CHAR\s*\(\s*(\d+)\s*\)", re.IGNORECASE)


def _un_caracter(argumento: str):
    """'x', N'x', '''' (comilla), CHAR(13) o NCHAR(241) → (carácter, cómo se escribe, es N''); si no, None."""
    literal = _UN_CARACTER_LITERAL.fullmatch(argumento)
    if literal:
        caracter = "'" if literal.group(2) == "''" else literal.group(2)
        return caracter, literal.group(2), bool(literal.group(1))
    funcion = _UN_CARACTER_CHAR.fullmatch(argumento)
    if funcion:
        return chr(int(funcion.group(1))), re.sub(r"\s+", "", argumento).upper(), False
    return None


def _armar_cadena(partes: List[tuple]) -> str:
    """Los caracteres de TRANSLATE: '.-/' si son literales; CHAR(13) + CHAR(10) + ' ' si hay CHAR()."""
    if all(not escrito.startswith(("CHAR(", "NCHAR(")) for _, escrito, _ in partes):
        prefijo = "N" if any(es_n for _, _, es_n in partes) else ""
        return f"{prefijo}'{''.join(escrito for _, escrito, _ in partes)}'"
    return " + ".join(escrito if escrito.startswith(("CHAR(", "NCHAR(")) else f"'{escrito}'"
                      for _, escrito, _ in partes)


def _translate_equivalente(base: str, pares: List[tuple]):
    """El TRANSLATE que da exactamente el mismo resultado que los REPLACE anidados; None si no lo hay.

    Comprobado en SQL Server (collation de la Caja, CI_AS):
    - solo un carácter por otro carácter: TRANSLATE no acepta palabras ('IGNORE_ON') ni eliminar (''): exige
      el mismo número de caracteres, y el truco REPLACE(TRANSLATE(x, '()', '||'), '|', '') borra también los
      '|' que ya traía el dato;
    - sin cadena: REPLACE(REPLACE(x, 'a', 'b'), 'b', 'c') convierte la «a» en «c» y TRANSLATE solo en «b»
      (al revés, primero b→c y luego a→b, sí es igual). Se compara sin mayúsculas, porque REPLACE con una
      collation CI también cambia la «B»;
    - sin repetir el carácter buscado (el segundo REPLACE no haría nada).
    """
    buscados, puestos = [], []
    for buscar, poner in pares:
        de, a = _un_caracter(buscar), _un_caracter(poner)
        if not de or not a:
            return None
        buscados.append(de)
        puestos.append(a)
    claves = [caracter.casefold() for caracter, _, _ in buscados]
    if len(set(claves)) != len(claves):
        return None
    for i, (puesto, _, _) in enumerate(puestos):
        if puesto.casefold() in claves[i + 1:]:
            return None
    return f"TRANSLATE({base}, {_armar_cadena(buscados)}, {_armar_cadena(puestos)})"


def _validar_replace_anidado(texto: str, con_textos: str, limpio: str) -> List[Hallazgo]:
    """Tres o más REPLACE anidados que TRANSLATE puede hacer igual (un carácter por otro): se usa TRANSLATE.

    `con_textos` trae el contenido de las comillas (los caracteres que se cambian); `limpio`, sin textos,
    sirve para no tomar un «REPLACE(» escrito dentro de un texto.
    """
    hallazgos = []
    usados = set()
    patron = re.compile(r"\bREPLACE\s*\(\s*REPLACE\s*\(\s*REPLACE\s*\(", re.IGNORECASE)
    for match in patron.finditer(con_textos):
        if any(inicio <= match.start() < fin for inicio, fin in usados):
            continue  # es parte de una cadena de REPLACE ya revisada
        if not patron.match(limpio, match.start()):
            continue  # está dentro de un texto entre comillas
        apertura = con_textos.index("(", match.start())
        contenido = _contenido_entre_parentesis(con_textos, apertura)
        usados.add((match.start(), apertura + len(contenido) + 2))
        desarmado = _desarmar_replace(con_textos[match.start():apertura + len(contenido) + 2])
        if not desarmado:
            continue
        base, pares = desarmado
        translate = _translate_equivalente(base, pares)
        if not translate:
            continue  # TRANSLATE no daría el mismo resultado: los REPLACE se quedan
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "REPLACE_ANIDADO_TRANSLATE",
            f"Se identificaron {len(pares)} REPLACE anidados. Usar TRANSLATE, ya que cambia "
            f"varios caracteres en una sola función y le da más legibilidad al código (ej.: {translate}).",
        ), "REPLACE"))
    return hallazgos


def _validar_transacciones(texto: str, limpio: str) -> List[Hallazgo]:
    """Toda transacción abierta (BEGIN TRAN) debe cerrarse con COMMIT."""
    inicios = list(re.finditer(r"\bBEGIN\s+(?:DISTRIBUTED\s+)?TRAN(?:SACTION)?\b", limpio, re.IGNORECASE))
    commits = len(re.findall(r"\bCOMMIT(?:\s+(?:TRAN(?:SACTION)?|WORK))?\b", limpio, re.IGNORECASE))
    if not inicios or commits >= len(inicios):
        return []
    if commits == 0:
        detalle = "pero ningún COMMIT"
    else:
        detalle = f"pero solo {commits} COMMIT para {len(inicios)} BEGIN TRANSACTION"
    return [_hallazgo(
        texto, inicios[commits].start(), "TRANSACCION_SIN_COMMIT",
        f"Se detectó una transacción abierta con BEGIN TRANSACTION {detalle}. Se recomienda confirmarla "
        f"con COMMIT TRANSACTION al terminar (y deshacerla con ROLLBACK en el CATCH), ya que una "
        f"transacción sin cerrar deja las tablas bloqueadas para los demás usuarios.",
    )]


def _validar_envio_correo(texto: str, limpio: str) -> List[Hallazgo]:
    """Enviar correos desde la base de datos (Database Mail) es crítico."""
    hallazgos = []
    for match in re.finditer(r"(?:\b\w+\s*\.\s*)*\bsp_send_dbmail\b", limpio, re.IGNORECASE):
        hallazgos.append(_hallazgo(
            texto, match.start(), "ENVIO_CORREO_DESDE_BD",
            f"Se identificó un envío de correo desde la base de datos ({_limpiar_nombre(match.group(0))}). "
            f"Se recomienda retirar el envío de correos desde la base de datos y evaluar alternativas para "
            f"gestionarlo desde la aplicación, ya que no es una responsabilidad propia de la base de datos y "
            f"genera dependencia de Database Mail.",
        ))
    return hallazgos


def _validar_numero_con_texto(texto: str, limpio: str) -> List[Hallazgo]:
    """Columna numérica comparada con un texto ('3001'): una observación con todas (usuaria, 8 nov.).

    Medio si alguna es de una temporal del script (tipo confirmado); bajo si todas son por el prefijo n, con la
    consulta para validar el tipo real.
    """
    # Con nombres todo en mayúsculas (NPRDESTADO), como en los PA antiguos: para validar (usuaria, 2 dic.).
    observado = numero_comparado_con_texto(texto, limpio, lambda posicion: _linea(texto, posicion), con_mayusculas=True)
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


def _validar_alter_de_procedimiento_nuevo(texto: str, limpio: str) -> List[Hallazgo]:
    """ALTER en un procedimiento recién creado y sin cambios en su historial: podría ser un CREATE (usuaria, 30 nov.)."""
    observado = alter_de_un_procedimiento_nuevo(texto, limpio, siempre=True)
    if not observado:
        return []
    posicion, mensaje = observado
    return [_hallazgo(texto, posicion, "ALTER_EN_PROCEDIMIENTO_NUEVO", mensaje)]


def _validar_create_de_procedimiento_existente(texto: str, limpio: str) -> List[Hallazgo]:
    """CREATE de un procedimiento cuyo encabezado ya registra cambios: podría ser un ALTER (usuaria, 9 dic., PRB09)."""
    observado = create_de_un_procedimiento_existente(texto, limpio)
    if not observado:
        return []
    posicion, mensaje = observado
    return [_hallazgo(texto, posicion, "CREATE_EN_PROCEDIMIENTO_EXISTENTE", mensaje)]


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


# Inicio de una nueva sentencia: separa las consultas del procedimiento.
_INICIO_SENTENCIA = re.compile(
    r";|\bGO\b|^\s*(?=(?:INSERT|UPDATE|DELETE|DECLARE|SET|IF|ELSE|END|BEGIN|RETURN|CREATE|DROP|"
    r"TRUNCATE|EXEC|EXECUTE|WHILE|MERGE|WITH)\b)",
    re.IGNORECASE | re.MULTILINE,
)
_VECES_MAXIMAS_MISMA_TABLA = 3

# Valor fijo con el que se filtra una columna del alias: «T.nConsCod = 2001» o «2001 = T.nConsCod» (también un texto).
_VALOR_FIJO = r"(-?\d+(?:\.\d+)?|N?'[^']*')"


# Una columna (M.nEstado) o una función de ella (ISNULL(M.nCanal, 0)): con qué se une el catálogo.
_LADO_DE_UNION = r"((?:[A-Za-z_]\w*\s*\([^()]*\)|[\w@#$\[\]]+(?:\s*\.\s*[\w$#\[\]]+)*))"
_CATALOGO_DISTINTO, _CATALOGO_POR_VALIDAR = "distinto", "validar"


def _se_une_con(tramo: str, alias: str) -> frozenset:
    """Con qué columnas (o expresiones) se iguala el alias: «f.nConsValor = c.nMonedaDeducible» -> {c.nmonedadeducible}.
    Los valores fijos no cuentan."""
    uno = re.escape(alias)
    encontrados = re.findall(rf"(?<![\w@#$.]){uno}\s*\.\s*\[?\w+\]?\s*=\s*{_LADO_DE_UNION}", tramo, re.IGNORECASE)
    encontrados += re.findall(rf"(?<![\w@#$.]){_LADO_DE_UNION}\s*=\s*{uno}\s*\.\s*\[?\w+\]?(?![\w$#])", tramo, re.IGNORECASE)
    normales = {re.sub(r"[\s\[\]]", "", lado).lower() for lado in encontrados}
    return frozenset(lado for lado in normales if re.search(r"[a-z_@]", lado))


def _tipo_de_catalogo(texto: str, limpio: str, inicio: int, fin: int, alias: List[str]) -> str:
    """¿Cada JOIN a la misma tabla filtra la misma columna con un valor fijo? Es un catálogo (Constante): cada JOIN
    trae una descripción diferente (estado, tipo de cuenta, tasa, canal).
    - «distinto»: cada JOIN con su propio código; no hay resultado que reutilizar (usuaria, 7 dic.,
      dbo.Pa_CapGetDatosCuentaCTS: #CONSTANTE T, T1, T2, T3 con nConsCod 2001, 1008, 2002, 100322).
    - «validar»: algún código se repite, pero por otra columna (moneda del monto y moneda del deducible, las dos con
      nConsCod 8): se pide validar si se pueden unificar (usuaria, 10 dic., PA_SiniestroCab_Sel_Siniestros).
    - vacío: no es un catálogo (la misma condición repetida, o a un JOIN le falta el valor fijo)."""
    if not alias or any(not a for a in alias) or len({a.lower() for a in alias}) != len(alias):
        return ""
    tramo = limpio[inicio:fin]
    filtros: List[Dict[str, str]] = []
    for nombre in alias:
        propios: Dict[str, str] = {}
        uno = re.escape(nombre)
        patrones = (
            rf"(?<![\w@#$.]){uno}\s*\.\s*\[?(\w+)\]?\s*=\s*{_VALOR_FIJO}",
            rf"{_VALOR_FIJO}\s*=\s*{uno}\s*\.\s*\[?(\w+)\]?(?![\w$#])",
        )
        for numero, patron in enumerate(patrones):
            for match in re.finditer(patron, tramo, re.IGNORECASE):
                columna, valor = (match.group(1), match.span(2)) if numero == 0 else (match.group(2), match.span(1))
                # El valor se lee del texto original: en «limpio» el contenido de los textos está vacío.
                propios[columna.lower()] = texto[inicio + valor[0]:inicio + valor[1]].strip()
        filtros.append(propios)
    comunes = set.intersection(*(set(f) for f in filtros))
    if any(len({f[columna] for f in filtros}) == len(filtros) for columna in comunes):
        return _CATALOGO_DISTINTO
    uniones = [_se_une_con(tramo, nombre) for nombre in alias]
    if comunes and all(uniones) and any(
            len({(f[columna], union) for f, union in zip(filtros, uniones)}) == len(filtros) for columna in comunes):
        return _CATALOGO_POR_VALIDAR
    return ""


def _validar_tabla_repetida(texto: str, limpio: str) -> List[Hallazgo]:
    """Una misma tabla unida con más de 3 JOIN dentro de una misma consulta (el FROM no se cuenta).

    Todas las tablas van en una sola observación, una viñeta por tabla (texto de la usuaria, 7 nov.). Los catálogos
    con un código repetido van aparte, para validar (usuaria, 10 dic.).
    """
    casos: List[Tuple[int, str, List[int], int]] = []  # (posición del 1.er JOIN, tabla, líneas, cuántos JOIN)
    catalogos: List[Tuple[int, str, List[int], int]] = []
    cortes = [m.start() for m in _INICIO_SENTENCIA.finditer(limpio)]
    # Un SELECT al inicio de línea y fuera de paréntesis también es una consulta
    # nueva (procedimientos sin ";"); dentro de paréntesis es una subconsulta.
    for match in re.finditer(r"^\s*(?=SELECT\b)", limpio, re.IGNORECASE | re.MULTILINE):
        if limpio.count("(", 0, match.start()) == limpio.count(")", 0, match.start()):
            cortes.append(match.start())
    cortes = sorted({0, len(limpio), *cortes})
    for inicio, fin in zip(cortes, cortes[1:]):
        accesos: Dict[str, List[int]] = {}
        nombres: Dict[str, str] = {}
        alias_de: Dict[str, List[str]] = {}
        for match in re.finditer(rf"\bJOIN\s+({_REFERENCIA})(?![\w$#.\]])(?!\s*\()",
                                 limpio[inicio:fin], re.IGNORECASE):
            nombre = _limpiar_nombre(match.group(1))
            clave = nombre.split(".")[-1].strip("[]").lower()  # dbo.Cliente y [Cliente] son la misma
            accesos.setdefault(clave, []).append(inicio + match.start(1))
            nombres.setdefault(clave, nombre)
            alias = re.match(r"\s*(?:WITH\s*\([^)]*\)\s*)?(?:AS\s+)?(?!ON\b|WITH\b)([A-Za-z_]\w*)",
                             limpio[inicio + match.end(1):fin], re.IGNORECASE)
            alias_de.setdefault(clave, []).append(alias.group(1) if alias else "")
        for clave, posiciones in accesos.items():
            if len(posiciones) <= _VECES_MAXIMAS_MISMA_TABLA:
                continue
            tipo = _tipo_de_catalogo(texto, limpio, inicio, fin, alias_de[clave])
            if tipo == _CATALOGO_DISTINTO:
                continue  # cada JOIN busca otra fila del catálogo (usuaria, 7 dic.)
            destino = catalogos if tipo == _CATALOGO_POR_VALIDAR else casos
            destino.append((posiciones[0], nombres[clave], sorted({_linea(texto, pos) for pos in posiciones}),
                            len(posiciones)))
    hallazgos = []
    if casos:
        hallazgos.append(_hallazgo_tabla_repetida(texto, casos))
    if catalogos:
        hallazgos.append(_hallazgo_catalogo_repetido(texto, catalogos))
    return hallazgos


def _con_grupos_por_tabla(hallazgo: Hallazgo, casos: List[Tuple[int, str, List[int], int]]) -> Hallazgo:
    """«Ver en el código» recorre tabla por tabla, en el orden de las viñetas (barra «Tabla 1 de 4: …»)."""
    hallazgo.grupos = [{"nombre": tabla, "lineas": numeros} for _, tabla, numeros, _ in casos]
    hallazgo.lineas = [n for grupo in hallazgo.grupos for n in grupo["lineas"]]
    return hallazgo


def _hallazgo_catalogo_repetido(texto: str, casos: List[Tuple[int, str, List[int], int]]) -> Hallazgo:
    """Idea de la usuaria (10 dic.): no quitarla, pedir que se valide si se pueden unificar o reducir los JOIN."""
    casos.sort()
    if len(casos) == 1:
        _, tabla, _, cantidad = casos[0]
        mensaje = (f"Se identificaron {cantidad} JOIN sobre la tabla '{tabla}' que, si bien obtienen datos distintos, "
                   f"consultan la misma tabla.")
    else:
        vinetas = "; ".join(f"'{tabla}' se utiliza en {cantidad} JOIN" for _, tabla, _, cantidad in casos)
        mensaje = (f"Se identificaron varios JOIN que, si bien obtienen datos distintos, consultan la misma tabla: "
                   f"{vinetas}.")
    return _con_grupos_por_tabla(_hallazgo(
        texto, casos[0][0], "TABLA_REPETIDA_VALIDAR",
        f"{mensaje} Se recomienda validar si es posible unificarlos o reducir la cantidad de JOIN, ya que cada uno es "
        f"un acceso adicional a la tabla.",
    ), casos)


def _hallazgo_tabla_repetida(texto: str, casos: List[Tuple[int, str, List[int], int]]) -> Hallazgo:
    casos.sort()
    vinetas = []
    for _, tabla, numeros, cantidad in casos:
        # Sin las líneas en el texto: van arriba de la tarjeta (usuaria, 21 nov.).
        vinetas.append(f"'{tabla}' se utiliza en {cantidad} JOIN")
    sujeto = "las siguientes tablas" if len(casos) > 1 else "la siguiente tabla"
    return _con_grupos_por_tabla(_hallazgo(
        texto, casos[0][0], "TABLA_REPETIDA_EN_CONSULTA",
        f"Se identificó el uso repetido de {sujeto} en los JOIN: {'; '.join(vinetas)}. Se recomienda evitar los "
        f"JOIN repetidos sobre una misma tabla y evaluar la reutilización de sus resultados, para reducir accesos "
        f"innecesarios y mejorar el rendimiento de la consulta.",
    ), casos)


def _fin_de_sentencia(limpio: str, inicio: int) -> int:
    """Donde termina la sentencia que empieza en `inicio`: ';', la siguiente instrucción o un SELECT
    al inicio de línea fuera de paréntesis (el SET de un UPDATE sigue siendo parte de él)."""
    profundidad = 0
    # Dentro de un CASE, su ELSE y su END no cierran la sentencia (UPDATE R SET x = CASE ... END FROM ... WHERE).
    casos_abiertos = 0
    for indice in range(inicio, len(limpio)):
        caracter = limpio[indice]
        if caracter in "cCeE" and (indice == 0 or not (limpio[indice - 1].isalnum() or limpio[indice - 1] in "_@#[.")):
            palabra = _CASE_O_END.match(limpio, indice)
            if palabra and palabra.group(0).upper() == "CASE":
                casos_abiertos += 1
            elif palabra and casos_abiertos:
                casos_abiertos -= 1
        if caracter == "(":
            profundidad += 1
        elif caracter == ")":
            profundidad = max(profundidad - 1, 0)
        elif profundidad == 0 and caracter == ";":
            return indice
        elif profundidad == 0 and caracter == "\n":
            siguiente = re.match(
                r"\n\s*(INSERT|UPDATE|DELETE|DECLARE|IF|ELSE|END|BEGIN|RETURN|CREATE|DROP|TRUNCATE|EXEC|"
                r"EXECUTE|WHILE|MERGE|WITH|SELECT|GO|PRINT|THROW|RAISERROR|COMMIT|ROLLBACK)\b",
                limpio[indice:], re.IGNORECASE,
            )
            if siguiente and not (casos_abiertos and siguiente.group(1).upper() in {"ELSE", "END"}):
                return indice
    return len(limpio)


_CASE_O_END = re.compile(r"(?:CASE|END)\b", re.IGNORECASE)


def _a_nivel_cero(sentencia: str, patron: str) -> bool:
    """El patrón aparece fuera de paréntesis (no en una subconsulta)."""
    for match in re.finditer(patron, sentencia, re.IGNORECASE):
        if sentencia.count("(", 0, match.start()) == sentencia.count(")", 0, match.start()):
            return True
    return False


def _validar_modificacion_sin_where(texto: str, limpio: str) -> List[Hallazgo]:
    """
    UPDATE o DELETE sobre una tabla física sin WHERE: afecta toda la tabla. No se marcan las
    temporales ni las variables de tabla, ni la sentencia con JOIN (el JOIN ya limita las filas).
    """
    hallazgos = []
    ctes = {n.lower() for n in re.findall(r"(?:\bWITH|,)\s*([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s+AS\s*\(", limpio, re.IGNORECASE)}
    patron = re.compile(
        rf"(?<![\w@#$])(UPDATE|DELETE)\s+(?:TOP\s*\([^)]*\)\s*)?(?:FROM\s+)?({_REFERENCIA})", re.IGNORECASE,
    )
    for match in patron.finditer(limpio):
        accion = match.group(1).upper()
        objetivo = _limpiar_nombre(match.group(2))
        # UPDATE STATISTICS, y el UPDATE SET / DELETE de un MERGE (WHEN MATCHED THEN UPDATE SET ...).
        if objetivo.upper() in {"STATISTICS", "SET"} or re.search(r"\bTHEN\s*$", limpio[:match.start()], re.IGNORECASE):
            continue
        sentencia = limpio[match.start():_fin_de_sentencia(limpio, match.end())]
        if _a_nivel_cero(sentencia, r"(?<![\w@#$])WHERE\b") or _a_nivel_cero(sentencia, r"(?<![\w@#$])(?:JOIN|APPLY)\b"):
            continue
        tabla = objetivo
        if "." not in objetivo and not _es_temporal(objetivo):
            # UPDATE c SET ... FROM dbo.Cliente c / DELETE c FROM dbo.Cliente c: el alias se resuelve en el FROM.
            origen = re.search(
                rf"\bFROM\s+({_REFERENCIA})\s+(?:AS\s+)?{re.escape(objetivo)}\b", sentencia, re.IGNORECASE)
            if origen:
                tabla = _limpiar_nombre(origen.group(1))
        if _es_temporal(tabla) or tabla.lower() in ctes:
            continue
        verbo, efecto = ("actualizar", "se modificarán") if accion == "UPDATE" else ("eliminar", "se eliminarán")
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "MODIFICACION_SIN_WHERE",
            f"Se identificó un {accion} sobre la tabla {tabla} sin condición WHERE, por lo que {efecto} todos "
            f"sus registros. Se recomienda agregar la condición WHERE que limite los registros a {verbo}, ya que "
            f"sin ella el cambio afecta a toda la tabla.",
        ), tabla, accion))
    return hallazgos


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


def verificar_procedimiento_normal(texto_sql: str, es_del_motor: bool = False, es_script: bool = False) -> List[Hallazgo]:
    """
    Aplica exclusivamente las reglas de procedimientos normales. Si el
    procedimiento pertenece al motor de base de datos (es_del_motor), se le
    permite el SELECT * (sus tablas son enormes); el resto de reglas se aplica igual.
    """
    limpio = _quitar_comentarios(texto_sql)
    # Igual que "limpio", pero con el contenido de los textos (para los mensajes que lo muestran).
    con_textos = _quitar_solo_comentarios(texto_sql)
    hallazgos: List[Hallazgo] = []
    hallazgos.extend(_validar_nombre_procedimiento(texto_sql, limpio))
    hallazgos.extend(_validar_control_flujo(texto_sql, limpio))
    hallazgos.extend(_validar_hints(texto_sql, limpio))
    hallazgos.extend(_validar_hints_bloqueo(texto_sql, limpio))
    hallazgos.extend(_validar_indice_forzado(texto_sql, limpio))
    hallazgos.extend(_validar_openxml(texto_sql, limpio))
    hallazgos.extend(_validar_temporales(texto_sql, limpio))
    hallazgos.extend(_validar_update_from_nolock(texto_sql, limpio))
    hallazgos.extend(_validar_modificacion_sin_where(texto_sql, limpio))
    hallazgos.extend(_validar_nolock_tablas_pesadas(texto_sql, limpio, es_script))
    hallazgos.extend(_validar_order_by_numerico(texto_sql, limpio))
    hallazgos.extend(_validar_cast_en_join(texto_sql, limpio))
    hallazgos.extend(_validar_sentencias(texto_sql, limpio))
    hallazgos.extend(_validar_sintaxis_prohibida(texto_sql, limpio))
    hallazgos.extend(_validar_varchar_max(texto_sql, limpio))
    hallazgos.extend(_validar_drop_table_if_exists(texto_sql))
    hallazgos.extend(_validar_eliminacion_temporal_con_procedimiento(texto_sql))
    hallazgos.extend(_validar_waitfor(texto_sql, con_textos))
    hallazgos.extend(_validar_raiserror(texto_sql, limpio))
    hallazgos.extend(_validar_transacciones(texto_sql, limpio))
    hallazgos.extend(_validar_envio_correo(texto_sql, limpio))
    hallazgos.extend(_validar_in_un_valor(texto_sql, limpio, con_textos))
    hallazgos.extend(_validar_left_como_like(texto_sql, con_textos))
    hallazgos.extend(_validar_replace_anidado(texto_sql, con_textos, limpio))
    hallazgos.extend(_validar_esquema_entre_bases(texto_sql, limpio))
    hallazgos.extend(_validar_encabezado(texto_sql, limpio))
    hallazgos.extend(_validar_alter_de_procedimiento_nuevo(texto_sql, limpio))
    hallazgos.extend(_validar_create_de_procedimiento_existente(texto_sql, limpio))
    hallazgos.extend(_validar_nombre_del_encabezado(texto_sql, limpio))
    hallazgos.extend(_validar_create_or_alter(texto_sql, limpio))
    hallazgos.extend(_validar_dependencia_bi(texto_sql, limpio))
    hallazgos.extend(_validar_numero_con_texto(texto_sql, limpio))
    hallazgos.extend(_validar_prefijo_parametros(texto_sql, limpio))
    hallazgos.extend(_validar_prefijo_variables(texto_sql, limpio))
    hallazgos.extend(_validar_tabla_repetida(texto_sql, limpio))
    hallazgos.extend(_validar_collate_temporales(texto_sql, limpio))
    hallazgos.extend(_validar_temporales_sin_crear(texto_sql, limpio))
    hallazgos.extend(_validar_temporal_sin_uso(texto_sql, limpio))
    hallazgos.extend(_validar_caracteres_danados(texto_sql))
    hallazgos.extend(_validar_collate_usado(texto_sql, limpio))
    hallazgos.extend(_validar_collate_openjson(texto_sql, limpio))
    hallazgos.extend(_validar_tipos_entre_temporales(texto_sql, limpio))
    hallazgos.extend(_validar_comentarios(texto_sql))
    hallazgos.extend(_validar_select_estrella_en_exists(texto_sql, limpio))
    hallazgos.extend(_validar_variables(texto_sql, limpio))
    hallazgos.extend(_validar_variables_de_tabla(texto_sql, limpio))
    # «;;» (usuaria, 29 nov.): SQL Server lo acepta, pero ensucia el código; baja.
    repetido = punto_y_coma_repetido(texto_sql, REGLAS_PROCEDIMIENTOS_NORMALES[REGLA_PUNTO_Y_COMA].severidad)
    if repetido:
        hallazgos.append(repetido)
    if es_del_motor:
        hallazgos = [h for h in hallazgos if h.regla not in {"SELECT_ESTRELLA_PROHIBIDO", REGLA_SELECT_EN_EXISTS}]
    # Las reglas desactivadas en el catálogo no se reportan.
    hallazgos = [h for h in hallazgos if REGLAS_PROCEDIMIENTOS_NORMALES[h.regla].activo]
    # Todos los SELECT * en una sola observación con el texto de la usuaria (7 nov.).
    return _agrupar_repetidos(unir_select_estrella(hallazgos))


def _validar_sintaxis_prohibida(texto: str, limpio: str) -> List[Hallazgo]:
    hallazgos = []
    for match in re.finditer(_CATALOGO_SISTEMA, limpio, re.IGNORECASE):
        objeto = _limpiar_nombre(match.group(0))
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "CATALOGO_SISTEMA_PROHIBIDO",
            f"Se detectó una consulta a {objeto}, una tabla interna de SQL Server. Consultar "
            f"solo las tablas del negocio, ya que un procedimiento no debe depender de las tablas internas del "
            f"motor.",
        ), objeto))
    for match in re.finditer(_SQL_DINAMICO, limpio, re.IGNORECASE):
        variable = re.search(r"@\w+", limpio[match.start():match.start() + 80])
        guardada = f" guardada en {variable.group(0)}" if variable else ""
        hallazgos.append(_con_elemento(_hallazgo(
            texto, match.start(), "SQL_DINAMICO_PROHIBIDO",
            f"Se identificó SQL dinámico: la consulta{guardada} se arma como texto y se ejecuta con EXEC o "
            f"sp_executesql. Se recomienda escribir la consulta directamente y usar parámetros para los "
            f"filtros, ya que el SQL dinámico es difícil de revisar y puede permitir ataques de inyección de SQL.",
        ), variable.group(0) if variable else None))
    hallazgos.extend(_validar_documentos_guardados(texto, limpio))
    return hallazgos


_TIPO_BINARIO = r"\b(?:VARBINARY|IMAGE)\b(?:\s*\(\s*(?:MAX|\d+)\s*\))?"
# Fin de un INSERT/UPDATE: punto y coma o el inicio de otra sentencia.
_FIN_ESCRITURA = re.compile(
    r";|(?<![\w@#$])(?:INSERT|UPDATE|DELETE|MERGE|DECLARE|RETURN|END|IF|BEGIN|COMMIT|ROLLBACK|EXEC(?:UTE)?|GO)\b",
    re.IGNORECASE,
)


def _validar_documentos_guardados(texto: str, limpio: str) -> List[Hallazgo]:
    """
    VARBINARY solo se marca cuando de verdad se guarda un documento en una tabla
    física: un INSERT/UPDATE que escribe un valor binario (variable o parámetro
    VARBINARY, CAST/CONVERT a VARBINARY, OPENROWSET SINGLE_BLOB) o una tabla
    física que agrega una columna VARBINARY. Consultarlo o declararlo no se marca.
    """
    hallazgos = []
    variables = {
        nombre.lower()
        for match in re.finditer(_TIPO_BINARIO, limpio, re.IGNORECASE)
        if (nombre := _nombre_declarado_antes(limpio, match.start())) and nombre.startswith("@")
    }
    pistas = [
        (rf"\b(?:CAST|CONVERT)\s*\((?:[^()]|\([^()]*\))*?{_TIPO_BINARIO}", "un valor convertido a VARBINARY"),
        (r"\bOPENROWSET\s*\([^)]*\bSINGLE_BLOB\b", "un archivo leído con OPENROWSET"),
    ]
    if variables:
        pistas.append((
            r"(?<![\w@])(" + "|".join(re.escape(v) for v in sorted(variables, key=len, reverse=True)) + r")\b",
            None,
        ))

    escrituras = re.finditer(
        rf"(?<![\w@#$])(INSERT(?:\s+INTO)?|UPDATE)\s+(?!(?:INTO|STATISTICS)\b)({_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}})",
        limpio, re.IGNORECASE,
    )
    for escritura in escrituras:
        tabla = escritura.group(2).strip()
        fin = _FIN_ESCRITURA.search(limpio, escritura.end())
        tramo_fin = fin.start() if fin else len(limpio)
        tramo = limpio[escritura.end():tramo_fin]
        if "." not in tabla and not _es_temporal(tabla):
            # UPDATE d SET ... FROM dbo.Documento d: el objetivo es la tabla del alias.
            alias = re.search(
                rf"\bFROM\s+({_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}})\s+(?:AS\s+)?{re.escape(tabla)}\b",
                tramo, re.IGNORECASE,
            )
            if alias:
                tabla = alias.group(1).strip()
        if _es_temporal(tabla):
            continue
        for patron, descripcion in pistas:
            pista = re.search(patron, tramo, re.IGNORECASE)
            if not pista:
                continue
            que = descripcion or f"la variable {pista.group(1)} (VARBINARY)"
            accion = "UPDATE" if escritura.group(1).upper() == "UPDATE" else "INSERT"
            # Se marca la línea del INSERT/UPDATE (donde se nombra la tabla en la que se guarda), no la del valor.
            hallazgos.append(_con_elemento(_hallazgo(
                texto, escritura.start(), "DOCUMENTO_GUARDADO_EN_BD",
                f"Se identificó que el procedimiento guarda un documento en la base de datos: {que} se "
                f"escribe en la tabla {tabla} con {accion}. Se recomienda guardar el documento en la solución "
                f"externa y registrar solo su ruta, ya que la base de datos es solo para datos transaccionales.",
            ), f"{que} se escribe en la tabla {tabla} con {accion}"))
            break

    # Una tabla física que agrega una columna para documentos.
    for match in re.finditer(
        rf"\b(CREATE\s+TABLE|ALTER\s+TABLE)\s+({_IDENTIFICADOR}(?:\s*\.\s*{_IDENTIFICADOR}){{0,2}})", limpio, re.IGNORECASE,
    ):
        tabla = match.group(2).strip()
        if _es_temporal(tabla):
            continue
        fin = re.search(r";|\bGO\b|(?<![\w@#$])(?:CREATE|ALTER|INSERT|UPDATE|DELETE|SELECT|DECLARE)\b", limpio[match.end():], re.IGNORECASE)
        tramo = limpio[match.end():match.end() + (fin.start() if fin else len(limpio))]
        columna = re.search(rf"({_IDENTIFICADOR})\s+{_TIPO_BINARIO}", tramo, re.IGNORECASE)
        if columna:
            hallazgos.append(_con_elemento(_hallazgo(
                texto, match.end() + columna.start(), "DOCUMENTO_GUARDADO_EN_BD",
                f"Se identificó que la tabla {tabla} tendrá la columna {columna.group(1)} de tipo VARBINARY para "
                f"guardar documentos. Se recomienda guardar el documento en la solución externa y registrar solo "
                f"su ruta, ya que la base de datos es solo para datos transaccionales.",
            ), f"la tabla {tabla} tendrá la columna {columna.group(1)} de tipo VARBINARY"))
    return hallazgos
